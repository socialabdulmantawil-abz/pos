import re
from datetime import timedelta

from django.contrib.auth import login, logout, update_session_auth_hash
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import CsrfViewMiddleware, get_token
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth

from accounts.models import User


router = Router()
PIN_PATTERN = re.compile(r'^[0-9]{6}$')
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION = timedelta(minutes=15)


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


class MessageOutput(Schema):
    detail: str


class CsrfTokenOutput(Schema):
    csrf_token: str


def _validate_pin(pin: str) -> None:
    if not PIN_PATTERN.fullmatch(pin):
        raise HttpError(400, 'PIN must contain exactly 6 digits')


def _require_csrf_token(request: HttpRequest) -> None:
    response = CsrfViewMiddleware(lambda _request: HttpResponse()).process_view(
        request,
        lambda _request: None,
        (),
        {},
    )
    if response is not None:
        raise HttpError(403, 'CSRF verification failed')


@router.get('/csrf', response=CsrfTokenOutput)
def csrf_token_view(request: HttpRequest):
    return {'csrf_token': get_token(request)}


@router.post('/login', response=LoginOutput)
def login_view(request: HttpRequest, payload: LoginInput):
    _require_csrf_token(request)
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
    _require_csrf_token(request)
    logout(request)
    return {'detail': 'Signed out'}


@router.post('/change-pin', response=MessageOutput, auth=django_auth)
def change_pin_view(request: HttpRequest, payload: PinChangeInput):
    _require_csrf_token(request)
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
