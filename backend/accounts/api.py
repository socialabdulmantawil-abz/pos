import re
from datetime import timedelta
from uuid import UUID

from django.contrib.auth import login, logout, update_session_auth_hash
from django.db import transaction
from django.http import HttpRequest
from django.middleware.csrf import get_token
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import Field

from accounts.models import User, UserBranch
from core.permissions import require_roles
from core.security import require_csrf_token
from organizations.models import Branch


router = Router()
employee_router = Router()
PIN_PATTERN = re.compile(r'^[0-9]{6}$')
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION = timedelta(minutes=15)
EMPLOYEE_MANAGERS = (User.ROLE_OWNER, User.ROLE_HR)


class LoginInput(Schema):
    business_code: str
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
    employee_number: str = Field(min_length=1, max_length=30)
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
    return {
        'id': employee.id,
        'employee_number': employee.employee_number,
        'full_name': employee.full_name,
        'role': employee.role,
        'is_active': employee.is_active,
        'must_change_pin': employee.must_change_pin,
        'branch_ids': branch_ids,
    }


def _employee_for_business(employee_id: UUID, business_id: UUID) -> User:
    try:
        return User.objects.get(id=employee_id, business_id=business_id)
    except User.DoesNotExist as exc:
        raise HttpError(404, 'Employee not found') from exc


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
        try:
            user = (
                User.objects.select_for_update()
                .select_related('business')
                .get(
                    business__code=payload.business_code,
                    employee_number=payload.employee_number,
                )
            )
        except User.DoesNotExist:
            auth_error = (401, 'Invalid credentials')
        else:
            if not user.is_active:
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
def list_employees(request: HttpRequest):
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    employees = User.objects.filter(business_id=request.user.business_id).order_by(
        'employee_number'
    )
    return [_employee_output(employee) for employee in employees]


@employee_router.post('/', response=EmployeeOutput, auth=django_auth)
def create_employee(request: HttpRequest, payload: EmployeeCreateInput):
    require_csrf_token(request)
    require_roles(request.user, *EMPLOYEE_MANAGERS)
    _validate_pin(payload.pin)
    _validate_role(payload.role)
    if request.user.role == User.ROLE_HR and payload.role == User.ROLE_OWNER:
        raise HttpError(403, 'HR cannot create owner accounts')
    branches = _validate_branch_ids(request.user.business_id, payload.branch_ids)

    if User.objects.filter(
        business_id=request.user.business_id,
        employee_number=payload.employee_number,
    ).exists():
        raise HttpError(409, 'Employee number already exists')

    with transaction.atomic():
        employee = User.objects.create_user(
            employee_number=payload.employee_number,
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
