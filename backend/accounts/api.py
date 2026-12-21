import re
import secrets
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from datetime import timedelta
from uuid import UUID

from django.contrib.auth import login, logout, update_session_auth_hash
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, HttpRequest
from django.middleware.csrf import get_token
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import Field

from accounts.models import (
    EmployeeDocument,
    EmployeeProfile,
    EmployeeProfileAudit,
    User,
    UserBranch,
)
from core.permissions import require_roles
from core.security import require_csrf_token
from organizations.models import Branch


router = Router()
employee_router = Router()
PIN_PATTERN = re.compile(r'^[0-9]{6}$')
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION = timedelta(minutes=15)
EMPLOYEE_MANAGERS = (User.ROLE_OWNER, User.ROLE_HR)
EMPLOYEE_ROLE_PREFIXES = {
    User.ROLE_OWNER: 'OWN',
    User.ROLE_HR: 'HR',
    User.ROLE_MANAGER: 'MGR',
    User.ROLE_CASHIER: 'CASH',
    User.ROLE_STOCK_CLERK: 'STK',
}


class LoginInput(Schema):
    business_code: str | None = None
    employee_number: str
    pin: str


class LoginOutput(Schema):
    employee_number: str
    full_name: str
    role: str
    must_change_pin: bool


class PinChangeInput(Schema):
    current_pin: str
    new_pin: str


class PinResetInput(Schema):
    new_pin: str


class PricePermissionInput(Schema):
    can_change_prices: bool


class MessageOutput(Schema):
    detail: str


class CsrfTokenOutput(Schema):
    csrf_token: str


class EmployeeCreateInput(Schema):
    employee_number: str | None = Field(default=None, min_length=1, max_length=30)
    full_name: str = Field(min_length=1, max_length=200)
    role: str
    pin: str
    branch_ids: list[UUID] = Field(default_factory=list)


class EmployeeUpdateInput(Schema):
    full_name: str = Field(min_length=1, max_length=200)
    role: str
    is_active: bool
    branch_ids: list[UUID]


class EmployeeOutput(Schema):
    id: UUID
    employee_number: str
    full_name: str
    role: str
    is_active: bool
    must_change_pin: bool
    branch_ids: list[UUID]
    profile_status: str = 'not_started'
    profile_completion: int = 0
    employment_status: str = 'onboarding'


PROFILE_FIELDS = (
    'date_of_birth',
    'present_address',
    'permanent_address',
    'mobile_number',
    'email_address',
    'government_id_type',
    'government_id_number',
    'emergency_contact_name',
    'emergency_contact_relationship',
    'emergency_contact_number',
    'sss_number',
    'philhealth_number',
    'pagibig_mid_number',
    'bir_tin',
    'position',
    'department',
    'date_hired',
    'employment_status',
)
PROFILE_COMPLETION_FIELDS = (
    'date_of_birth',
    'present_address',
    'mobile_number',
    'position',
    'department',
    'date_hired',
)


class EmployeeOnboardingInput(Schema):
    full_name: str = Field(min_length=1, max_length=200)
    role: str
    pin: str | None = None
    branch_ids: list[UUID] = Field(default_factory=list)
    is_draft: bool = True
    pos_access_enabled: bool = False
    date_of_birth: date | None = None
    present_address: str = ''
    permanent_address: str = ''
    mobile_number: str = ''
    email_address: str = ''
    government_id_type: str = ''
    government_id_number: str = ''
    emergency_contact_name: str = ''
    emergency_contact_relationship: str = ''
    emergency_contact_number: str = ''
    sss_number: str = ''
    philhealth_number: str = ''
    pagibig_mid_number: str = ''
    bir_tin: str = ''
    position: str = ''
    department: str = ''
    date_hired: date | None = None
    employment_status: str = EmployeeProfile.STATUS_ONBOARDING


class EmployeeProfileUpdateInput(Schema):
    full_name: str = Field(min_length=1, max_length=200)
    is_draft: bool
    date_of_birth: date | None = None
    present_address: str = ''
    permanent_address: str = ''
    mobile_number: str = ''
    email_address: str = ''
    government_id_type: str = ''
    government_id_number: str = ''
    emergency_contact_name: str = ''
    emergency_contact_relationship: str = ''
    emergency_contact_number: str = ''
    sss_number: str = ''
    philhealth_number: str = ''
    pagibig_mid_number: str = ''
    bir_tin: str = ''
    position: str = ''
    department: str = ''
    date_hired: date | None = None
    employment_status: str = EmployeeProfile.STATUS_ONBOARDING


class EmployeePosAccessInput(Schema):
    role: str
    branch_ids: list[UUID] = Field(default_factory=list)
    enabled: bool
    pin: str | None = None


class EmployeeProfileOutput(Schema):
    id: UUID
    employee_number: str
    full_name: str
    role: str
    is_active: bool
    must_change_pin: bool
    branch_ids: list[UUID]
    profile_status: str
    profile_completion: int
    employment_status: str
    profile: dict
    documents: list[dict]


class EmployeeDocumentOutput(Schema):
    id: UUID
    filename: str
    content_type: str
    file_size: int
    created_at: datetime


class EmployeeAuditOutput(Schema):
    action: str
    changed_fields: list[str]
    actor_name: str
    created_at: datetime


def _validate_pin(pin: str) -> None:
    if not PIN_PATTERN.fullmatch(pin):
        raise HttpError(400, 'PIN must contain exactly 6 digits')


def _validate_role(role: str) -> None:
    if role not in dict(User.ROLE_CHOICES):
        raise HttpError(400, 'Invalid employee role')


def _validate_branch_ids(business_id: UUID, branch_ids: list[UUID]) -> list[Branch]:
    unique_ids = set(branch_ids)
    branches = list(Branch.objects.filter(business_id=business_id, id__in=unique_ids))
    if len(branches) != len(unique_ids):
        raise HttpError(400, 'Branches must belong to your business')
    return branches


def _employee_output(employee: User) -> dict:
    branch_ids = list(
        employee.branch_assignments.filter(business_id=employee.business_id)
        .order_by('branch_id')
        .values_list('branch_id', flat=True)
    )
    try:
        profile = employee.employee_profile
    except EmployeeProfile.DoesNotExist:
        profile = None
    completion_values = [employee.full_name]
    if profile:
        completion_values.extend(
            getattr(profile, field)
            for field in PROFILE_COMPLETION_FIELDS
        )
    completed = sum(bool(value) for value in completion_values)
    completion = round(completed / (len(PROFILE_COMPLETION_FIELDS) + 1) * 100)
    return {
        'id': employee.id,
        'employee_number': employee.employee_number,
        'full_name': employee.full_name,
        'role': employee.role,
        'is_active': employee.is_active,
        'must_change_pin': employee.must_change_pin,
        'branch_ids': branch_ids,
        'profile_status': (
            'not_started' if profile is None else 'draft' if profile.is_draft else 'complete'
        ),
        'profile_completion': completion,
        'employment_status': (
            EmployeeProfile.STATUS_ONBOARDING if profile is None else profile.employment_status
        ),
    }


def _validate_profile_values(values: dict, is_draft: bool) -> dict:
    values = {
        key: value.strip().upper() if isinstance(value, str) and key != 'employment_status' else value
        for key, value in values.items()
    }
    if values.get('date_of_birth') and values['date_of_birth'] > date.today():
        raise HttpError(400, 'Date of birth cannot be in the future')
    if values.get('date_hired') and values['date_hired'] > date.today():
        raise HttpError(400, 'Date hired cannot be in the future')
    if values.get('employment_status') not in dict(EmployeeProfile.STATUS_CHOICES):
        raise HttpError(400, 'Invalid employment status')
    if is_draft:
        values['employment_status'] = EmployeeProfile.STATUS_ONBOARDING
    email = values.get('email_address', '')
    if email and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise HttpError(400, 'Enter a valid email address')

    for field in ('mobile_number', 'emergency_contact_number'):
        number = values.get(field, '')
        if number and not re.fullmatch(r'(?:\+?63|0)9\d{9}', re.sub(r'[\s()-]', '', number)):
            raise HttpError(400, f'{field.replace("_", " ").capitalize()} must be a valid Philippine mobile number')

    government_id_type = values.get('government_id_type', '')
    government_id_number = values.get('government_id_number', '')
    if bool(government_id_type) != bool(government_id_number):
        raise HttpError(400, 'Government-issued ID type and number must be provided together')

    for field, label, valid_lengths in (
        ('sss_number', 'SSS number', {10}),
        ('philhealth_number', 'PhilHealth number', {12}),
        ('pagibig_mid_number', 'Pag-IBIG MID number', {12}),
        ('bir_tin', 'BIR TIN', {9, 12}),
    ):
        value = values.get(field, '')
        if value:
            digits = re.sub(r'\D', '', value)
            if len(digits) not in valid_lengths:
                expected = '9 or 12' if len(valid_lengths) > 1 else str(next(iter(valid_lengths)))
                raise HttpError(400, f'{label} must contain {expected} digits')
            values[field] = digits

    if not is_draft:
        missing = []
        if not values.get('date_of_birth'):
            missing.append('date of birth')
        for field, label in (
            ('present_address', 'present address'),
            ('mobile_number', 'mobile number'),
            ('position', 'job position'),
            ('department', 'department'),
            ('date_hired', 'date hired'),
        ):
            if not values.get(field):
                missing.append(label)
        if missing:
            raise HttpError(400, f'Required before submission: {", ".join(missing)}')
    return values


def _record_profile_audit(
    actor: User,
    employee: User,
    action: str,
    changed_fields: list[str],
) -> None:
    EmployeeProfileAudit.objects.create(
        business=employee.business,
        employee=employee,
        actor=actor,
        action=action,
        changed_fields=sorted(set(changed_fields)),
    )


def _profile_detail_output(employee: User) -> dict:
    result = _employee_output(employee)
    try:
        profile = employee.employee_profile
    except EmployeeProfile.DoesNotExist:
        profile = None
    result['profile'] = {
        field: getattr(profile, field) if profile else None
        for field in PROFILE_FIELDS
    }
    result['documents'] = list(
        employee.private_documents.order_by('-created_at').values(
            'id', 'filename', 'content_type', 'file_size', 'created_at'
        )
    )
    return result


def _employee_for_business(employee_id: UUID, business_id: UUID) -> User:
    try:
        return User.objects.get(id=employee_id, business_id=business_id)
    except User.DoesNotExist as exc:
        raise HttpError(404, 'Employee not found') from exc


def _next_employee_number(business_id: UUID, role: str) -> str:
    prefix = EMPLOYEE_ROLE_PREFIXES[role]
    pattern = re.compile(rf'^{re.escape(prefix)}-(\d+)$')
    highest = 0
    for number in User.objects.filter(
        business_id=business_id,
        employee_number__startswith=f'{prefix}-',
    ).values_list('employee_number', flat=True):
        match = pattern.match(number)
        if match:
            highest = max(highest, int(match.group(1)))
    return f'{prefix}-{highest + 1:04d}'


@router.get('/csrf', response=CsrfTokenOutput)
def csrf_token_view(request: HttpRequest):
    return {'csrf_token': get_token(request)}


@router.post('/login', response=LoginOutput)
def login_view(request: HttpRequest, payload: LoginInput):
    require_csrf_token(request)
    _validate_pin(payload.pin)
    now = timezone.now()
    auth_error = None

    with transaction.atomic():
        queryset = (
            User.objects.select_for_update()
            .select_related('business')
            .filter(employee_number=payload.employee_number)
        )
        if payload.business_code:
            queryset = queryset.filter(business__code=payload.business_code)
        candidates = list(queryset)
        if len(candidates) == 1:
            user = candidates[0]
        elif len(candidates) > 1:
            pin_matches = [
                candidate
                for candidate in candidates
                if candidate.check_password(payload.pin)
            ]
            user = pin_matches[0] if len(pin_matches) == 1 else None
        else:
            user = None

        if user is None:
            auth_error = (401, 'Invalid credentials')
        elif not user.is_active:
            auth_error = (401, 'Invalid credentials')
        elif user.locked_until and user.locked_until > now:
            auth_error = (403, 'Account temporarily locked')
        else:
            lock_expired = user.locked_until is not None
            if lock_expired:
                user.locked_until = None
                user.failed_attempts = 0

            if not user.check_password(payload.pin):
                user.failed_attempts += 1
                update_fields = ['failed_attempts']
                if lock_expired or user.failed_attempts >= MAX_FAILED_ATTEMPTS:
                    update_fields.append('locked_until')
                if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
                    user.locked_until = now + LOCKOUT_DURATION
                user.save(update_fields=update_fields)
                auth_error = (401, 'Invalid credentials')
            else:
                user.failed_attempts = 0
                user.locked_until = None
                user.save(update_fields=['failed_attempts', 'locked_until'])
                login(
                    request,
                    user,
                    backend='django.contrib.auth.backends.ModelBackend',
                )

    if auth_error:
        raise HttpError(*auth_error)

    return {
        'employee_number': user.employee_number,
        'full_name': user.full_name,
        'role': user.role,
        'must_change_pin': user.must_change_pin,
    }


@router.get('/me', response=LoginOutput, auth=django_auth)
def current_user_view(request: HttpRequest):
    return {
        'employee_number': request.user.employee_number,
        'full_name': request.user.full_name,
        'role': request.user.role,
        'must_change_pin': request.user.must_change_pin,
    }


@router.post('/logout', response=MessageOutput, auth=django_auth)
def logout_view(request: HttpRequest):
    require_csrf_token(request)
    logout(request)
    return {'detail': 'Signed out'}


@router.post('/change-pin', response=MessageOutput, auth=django_auth)
def change_pin_view(request: HttpRequest, payload: PinChangeInput):
    require_csrf_token(request)
    _validate_pin(payload.current_pin)
    _validate_pin(payload.new_pin)

    user = request.user
    if not user.check_password(payload.current_pin):
        raise HttpError(400, 'Current PIN is incorrect')

    user.set_password(payload.new_pin)
    user.must_change_pin = False
    user.save(update_fields=['password', 'must_change_pin'])
    update_session_auth_hash(request, user)
    return {'detail': 'PIN changed'}


@employee_router.get('/', response=list[EmployeeOutput], auth=django_auth)
def list_employees(request: HttpRequest, search: str | None = None):
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employees = User.objects.filter(business_id=request.user.business_id).select_related(
        'employee_profile'
    ).prefetch_related('branch_assignments').order_by(
        'employee_number'
    )
    if search and search.strip():
        query = search.strip()
        employees = employees.filter(
            Q(full_name__icontains=query)
            | Q(employee_number__icontains=query)
            | Q(role__icontains=query)
            | Q(employee_profile__position__icontains=query)
            | Q(employee_profile__department__icontains=query)
        ).distinct()
    return [_employee_output(employee) for employee in employees]


@employee_router.get('', response=list[EmployeeOutput], auth=django_auth)
def list_employees_without_slash(request: HttpRequest):
    return list_employees(request)


@employee_router.post('/onboard', response=EmployeeProfileOutput, auth=django_auth)
def onboard_employee(request: HttpRequest, payload: EmployeeOnboardingInput):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    _validate_role(payload.role)
    if request.user.role == User.ROLE_HR and payload.role == User.ROLE_OWNER:
        raise HttpError(403, 'HR cannot create owner accounts')
    if payload.pin:
        _validate_pin(payload.pin)
    if not payload.is_draft and payload.pos_access_enabled and not payload.pin:
        raise HttpError(400, 'A temporary six-digit PIN is required to enable POS access')

    profile_values = _validate_profile_values(
        {field: getattr(payload, field) for field in PROFILE_FIELDS},
        payload.is_draft,
    )
    branches = _validate_branch_ids(request.user.business_id, payload.branch_ids)
    with transaction.atomic():
        employee_number = _next_employee_number(request.user.business_id, payload.role)
        while User.objects.filter(
            business_id=request.user.business_id,
            employee_number=employee_number,
        ).exists():
            prefix, sequence = employee_number.rsplit('-', 1)
            employee_number = f'{prefix}-{int(sequence) + 1:04d}'

        employment_status = (
            EmployeeProfile.STATUS_ONBOARDING
            if payload.is_draft
            else profile_values['employment_status']
        )
        profile_values['employment_status'] = employment_status
        employee = User.objects.create_user(
            employee_number=employee_number,
            business=request.user.business,
            pin=payload.pin if payload.pos_access_enabled and not payload.is_draft else secrets.token_urlsafe(32),
            full_name=payload.full_name.strip().upper(),
            role=payload.role,
            is_active=(
                payload.pos_access_enabled
                and not payload.is_draft
                and employment_status == EmployeeProfile.STATUS_ACTIVE
            ),
        )
        if not payload.pos_access_enabled or payload.is_draft:
            employee.set_unusable_password()
            employee.save(update_fields=['password'])
        UserBranch.objects.bulk_create([
            UserBranch(business=request.user.business, user=employee, branch=branch)
            for branch in branches
        ])
        profile = EmployeeProfile.objects.create(
            business=request.user.business,
            user=employee,
            **profile_values,
            is_draft=payload.is_draft,
        )
        _record_profile_audit(
            request.user,
            employee,
            'draft_saved' if profile.is_draft else 'profile_submitted',
            ['full_name', *PROFILE_FIELDS, 'role', 'branch_ids', 'pos_access_enabled'],
        )
    return _profile_detail_output(employee)


@employee_router.get('/{employee_id}/201-file', response=EmployeeProfileOutput, auth=django_auth)
def get_employee_201_file(request: HttpRequest, employee_id: UUID):
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employee = _employee_for_business(employee_id, request.user.business_id)
    return _profile_detail_output(employee)


@employee_router.put('/{employee_id}/201-file', response=EmployeeProfileOutput, auth=django_auth)
def update_employee_201_file(
    request: HttpRequest,
    employee_id: UUID,
    payload: EmployeeProfileUpdateInput,
):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employee = _employee_for_business(employee_id, request.user.business_id)
    if request.user.role == User.ROLE_HR and employee.role == User.ROLE_OWNER:
        raise HttpError(403, 'HR cannot edit owner employee records')
    values = _validate_profile_values(
        {field: getattr(payload, field) for field in PROFILE_FIELDS},
        payload.is_draft,
    )

    with transaction.atomic():
        profile, _ = EmployeeProfile.objects.get_or_create(
            business=employee.business,
            user=employee,
        )
        old_status = profile.employment_status
        changed_fields = ['full_name']
        for field in PROFILE_FIELDS:
            if getattr(profile, field) != values[field]:
                changed_fields.append(field)
            setattr(profile, field, values[field])
        profile.is_draft = payload.is_draft
        if not payload.is_draft:
            profile.employment_status = values['employment_status']
        profile.save()
        employee.full_name = payload.full_name.strip().upper()
        update_fields = ['full_name', 'updated_at']
        if profile.employment_status == EmployeeProfile.STATUS_TERMINATED:
            employee.is_active = False
            update_fields.append('is_active')
        employee.save(update_fields=update_fields)
        if old_status != profile.employment_status:
            changed_fields.append('employment_status')
        _record_profile_audit(
            request.user,
            employee,
            'draft_saved' if profile.is_draft else 'profile_submitted' if old_status == EmployeeProfile.STATUS_ONBOARDING else 'profile_updated',
            changed_fields,
        )
    return _profile_detail_output(employee)


@employee_router.patch('/{employee_id}/pos-access', response=EmployeeOutput, auth=django_auth)
def update_employee_pos_access(
    request: HttpRequest,
    employee_id: UUID,
    payload: EmployeePosAccessInput,
):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    _validate_role(payload.role)
    employee = _employee_for_business(employee_id, request.user.business_id)
    if request.user.role == User.ROLE_HR and employee.role == User.ROLE_OWNER:
        raise HttpError(403, 'HR cannot edit owner POS access')
    if request.user.role == User.ROLE_HR and payload.role == User.ROLE_OWNER:
        raise HttpError(403, 'HR cannot assign the owner POS role')
    branches = _validate_branch_ids(request.user.business_id, payload.branch_ids)
    if payload.pin:
        _validate_pin(payload.pin)

    try:
        profile = employee.employee_profile
    except EmployeeProfile.DoesNotExist:
        profile = None
    if payload.enabled and profile and profile.employment_status == EmployeeProfile.STATUS_TERMINATED:
        raise HttpError(400, 'Terminated employees cannot have POS access')
    if payload.enabled and not employee.has_usable_password() and not payload.pin:
        raise HttpError(400, 'A temporary six-digit PIN is required to enable POS access')

    with transaction.atomic():
        employee.role = payload.role
        employee.is_active = payload.enabled and (
            profile is None or profile.employment_status == EmployeeProfile.STATUS_ACTIVE
        )
        if payload.pin:
            employee.set_password(payload.pin)
            employee.must_change_pin = True
        employee.save(update_fields=['role', 'is_active', 'password', 'must_change_pin', 'updated_at'])
        employee.branch_assignments.filter(business_id=request.user.business_id).delete()
        UserBranch.objects.bulk_create([
            UserBranch(business=request.user.business, user=employee, branch=branch)
            for branch in branches
        ])
        _record_profile_audit(
            request.user,
            employee,
            'pos_access_updated',
            ['role', 'branch_ids', 'pos_access_enabled', *(['pin_reset'] if payload.pin else [])],
        )
    return _employee_output(employee)


@employee_router.get('/{employee_id}/audit', response=list[EmployeeAuditOutput], auth=django_auth)
def employee_profile_audit(request: HttpRequest, employee_id: UUID):
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employee = _employee_for_business(employee_id, request.user.business_id)
    events = EmployeeProfileAudit.objects.filter(
        business_id=request.user.business_id,
        employee=employee,
    ).select_related('actor').order_by('-created_at')
    return [
        {
            'action': event.action,
            'changed_fields': event.changed_fields,
            'actor_name': event.actor.full_name,
            'created_at': event.created_at,
        }
        for event in events
    ]


@employee_router.get('/{employee_id}/documents', response=list[EmployeeDocumentOutput], auth=django_auth)
def list_employee_documents(request: HttpRequest, employee_id: UUID):
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employee = _employee_for_business(employee_id, request.user.business_id)
    return EmployeeDocument.objects.filter(
        business_id=request.user.business_id,
        employee=employee,
    ).order_by('-created_at').values('id', 'filename', 'content_type', 'file_size', 'created_at')


@employee_router.post('/{employee_id}/documents', response=EmployeeDocumentOutput, auth=django_auth)
def upload_employee_document(request: HttpRequest, employee_id: UUID):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employee = _employee_for_business(employee_id, request.user.business_id)
    uploaded_file = request.FILES.get('file')
    if uploaded_file is None:
        raise HttpError(400, 'Choose a PDF, JPG, or PNG file')
    max_size = 5 * 1024 * 1024
    if uploaded_file.size > max_size:
        raise HttpError(400, 'Documents must be 5 MB or smaller')
    suffix = Path(uploaded_file.name).suffix.lower()
    expected = {
        '.pdf': ('application/pdf', b'%PDF-'),
        '.png': ('image/png', b'\x89PNG\r\n\x1a\n'),
        '.jpg': ('image/jpeg', b'\xff\xd8\xff'),
        '.jpeg': ('image/jpeg', b'\xff\xd8\xff'),
    }.get(suffix)
    if expected is None:
        raise HttpError(400, 'Only PDF, JPG, and PNG documents are allowed')
    content = uploaded_file.read(max_size + 1)
    content_type, signature = expected
    if len(content) > max_size or not content.startswith(signature):
        raise HttpError(400, 'The file contents do not match the selected document type')

    with transaction.atomic():
        document = EmployeeDocument.objects.create(
            business=request.user.business,
            employee=employee,
            uploaded_by=request.user,
            filename=Path(uploaded_file.name).name[:255],
            content_type=content_type,
            file_size=len(content),
            content=content,
        )
        _record_profile_audit(request.user, employee, 'document_uploaded', ['documents'])
    return {
        'id': document.id,
        'filename': document.filename,
        'content_type': document.content_type,
        'file_size': document.file_size,
        'created_at': document.created_at,
    }


@employee_router.get('/{employee_id}/documents/{document_id}/download', auth=django_auth)
def download_employee_document(
    request: HttpRequest,
    employee_id: UUID,
    document_id: UUID,
):
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employee = _employee_for_business(employee_id, request.user.business_id)
    try:
        document = EmployeeDocument.objects.get(
            id=document_id,
            business_id=request.user.business_id,
            employee=employee,
        )
    except EmployeeDocument.DoesNotExist as exc:
        raise HttpError(404, 'Employee document not found') from exc
    return FileResponse(
        BytesIO(bytes(document.content)),
        as_attachment=True,
        filename=document.filename,
        content_type=document.content_type,
    )


@employee_router.delete('/{employee_id}/documents/{document_id}', response=MessageOutput, auth=django_auth)
def delete_employee_document(
    request: HttpRequest,
    employee_id: UUID,
    document_id: UUID,
):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employee = _employee_for_business(employee_id, request.user.business_id)
    try:
        document = EmployeeDocument.objects.get(
            id=document_id,
            business_id=request.user.business_id,
            employee=employee,
        )
    except EmployeeDocument.DoesNotExist as exc:
        raise HttpError(404, 'Employee document not found') from exc
    with transaction.atomic():
        document.delete()
        _record_profile_audit(request.user, employee, 'document_deleted', ['documents'])
    return {'detail': 'Employee document deleted'}


@employee_router.post('/', response=EmployeeOutput, auth=django_auth)
def create_employee(request: HttpRequest, payload: EmployeeCreateInput):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    _validate_pin(payload.pin)
    _validate_role(payload.role)
    if request.user.role == User.ROLE_HR and payload.role == User.ROLE_OWNER:
        raise HttpError(403, 'HR cannot create owner accounts')
    branches = _validate_branch_ids(request.user.business_id, payload.branch_ids)

    with transaction.atomic():
        employee_number = payload.employee_number or _next_employee_number(
            request.user.business_id, payload.role
        )
        if User.objects.filter(
            business_id=request.user.business_id,
            employee_number=employee_number,
        ).exists():
            raise HttpError(409, 'Employee number already exists')

        employee = User.objects.create_user(
            employee_number=employee_number,
            business=request.user.business,
            pin=payload.pin,
            full_name=payload.full_name,
            role=payload.role,
        )
        UserBranch.objects.bulk_create(
            [
                UserBranch(
                    business=request.user.business,
                    user=employee,
                    branch=branch,
                )
                for branch in branches
            ]
        )

    return _employee_output(employee)


@employee_router.put('/{employee_id}', response=EmployeeOutput, auth=django_auth)
def update_employee(
    request: HttpRequest,
    employee_id: UUID,
    payload: EmployeeUpdateInput,
):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    _validate_role(payload.role)
    employee = _employee_for_business(employee_id, request.user.business_id)
    if request.user.role == User.ROLE_HR:
        if employee.role == User.ROLE_OWNER:
            raise HttpError(403, 'HR cannot change owner accounts')
        if employee.id == request.user.id and payload.role != request.user.role:
            raise HttpError(403, 'HR cannot change its own role')
    branches = _validate_branch_ids(request.user.business_id, payload.branch_ids)

    with transaction.atomic():
        employee.full_name = payload.full_name
        employee.role = payload.role
        employee.is_active = payload.is_active
        employee.save(update_fields=['full_name', 'role', 'is_active', 'updated_at'])
        employee.branch_assignments.filter(
            business_id=request.user.business_id
        ).delete()
        UserBranch.objects.bulk_create(
            [
                UserBranch(
                    business=request.user.business,
                    user=employee,
                    branch=branch,
                )
                for branch in branches
            ]
        )

    return _employee_output(employee)


@employee_router.post(
    '/{employee_id}/reset-pin',
    response=MessageOutput,
    auth=django_auth,
)
def reset_employee_pin(
    request: HttpRequest,
    employee_id: UUID,
    payload: PinResetInput,
):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    _validate_pin(payload.new_pin)
    employee = _employee_for_business(employee_id, request.user.business_id)
    if employee.id == request.user.id:
        raise HttpError(400, 'Use the change PIN endpoint for your own account')
    if request.user.role == User.ROLE_HR and employee.role == User.ROLE_OWNER:
        raise HttpError(403, 'HR cannot reset the owner PIN')

    employee.set_password(payload.new_pin)
    employee.must_change_pin = True
    employee.failed_attempts = 0
    employee.locked_until = None
    employee.save(
        update_fields=[
            'password',
            'must_change_pin',
            'failed_attempts',
            'locked_until',
            'updated_at',
        ]
    )
    return {'detail': 'PIN reset'}


@employee_router.patch(
    '/{employee_id}/price-permission',
    response=EmployeeOutput,
    auth=django_auth,
)
def update_price_permission(
    request: HttpRequest,
    employee_id: UUID,
    payload: PricePermissionInput,
):
    require_csrf_token(request)
    require_roles(request.user, User.ROLE_OWNER)
    employee = _employee_for_business(employee_id, request.user.business_id)
    employee.can_change_prices = payload.can_change_prices
    employee.save(update_fields=['can_change_prices', 'updated_at'])
    return _employee_output(employee)
