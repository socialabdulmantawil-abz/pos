from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError, transaction
from django.http import HttpRequest
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from django.utils import timezone
from pydantic import Field

from accounts.models import User, UserBranch
from core.permissions import require_roles
from core.security import require_csrf_token
from organizations.models import Branch

from .models import (
    CreditAccount,
    CreditInstallment,
    CreditLoan,
    CreditPayment,
    Customer,
)
from .services import (
    CreditRuleViolation,
    credit_summary,
    issue_loan,
    loan_outstanding,
    process_overdue_limit_reductions,
    record_payment,
)


router = Router()
CREDIT_MANAGERS = (User.ROLE_OWNER, User.ROLE_MANAGER)


class CustomerInput(Schema):
    full_name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=1, max_length=32)


class CustomerOutput(Schema):
    id: UUID
    full_name: str
    phone: str
    current_limit: Decimal


class CreditSummaryOutput(Schema):
    current_limit: Decimal
    outstanding_balance: Decimal
    available_limit: Decimal
    eligible_to_borrow: bool
    repayment_gate_satisfied: bool
    overdue_balance: Decimal


class CreditLoanInput(Schema):
    branch_id: UUID
    principal: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    repayment_plan: str
    request_id: UUID


class CreditPaymentInput(Schema):
    branch_id: UUID
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    request_id: UUID


class CreditInstallmentOutput(Schema):
    number: int
    amount: Decimal
    due_at: datetime
    paid_at: datetime | None
    outstanding: Decimal


class CreditPaymentOutput(Schema):
    id: UUID
    branch_id: UUID
    request_id: UUID
    amount: Decimal
    paid_at: datetime


class CreditLoanOutput(Schema):
    id: UUID
    branch_id: UUID
    principal: Decimal
    repayment_plan: str
    request_id: UUID
    opened_at: datetime
    due_at: datetime
    status: str
    overdue_at: datetime | None
    repaid_at: datetime | None
    repaid_on_time: bool | None
    outstanding: Decimal
    installments: list[CreditInstallmentOutput]
    payments: list[CreditPaymentOutput]


def _customer_for_business(customer_id: UUID, business_id: UUID) -> Customer:
    try:
        return Customer.objects.select_related('credit_account').get(
            id=customer_id,
            business_id=business_id,
        )
    except Customer.DoesNotExist as exc:
        raise HttpError(404, 'Customer not found') from exc


def _branch_for_user(request: HttpRequest, branch_id: UUID) -> Branch:
    try:
        branch = Branch.objects.get(
            id=branch_id,
            business_id=request.user.business_id,
            is_active=True,
        )
    except Branch.DoesNotExist as exc:
        raise HttpError(404, 'Branch not found') from exc

    if request.user.role != User.ROLE_OWNER and not UserBranch.objects.filter(
        business_id=request.user.business_id,
        user=request.user,
        branch=branch,
    ).exists():
        raise HttpError(403, 'You are not assigned to this branch')
    return branch


def _payment_output(payment: CreditPayment) -> dict:
    return {
        'id': payment.id,
        'branch_id': payment.branch_id,
        'request_id': payment.request_id,
        'amount': payment.amount,
        'paid_at': payment.paid_at,
    }


def _loan_output(loan: CreditLoan) -> dict:
    installments = []
    for installment in loan.installments.order_by('number'):
        allocated = sum(
            (allocation.amount for allocation in installment.allocations.all()),
            Decimal('0.00'),
        )
        installments.append({
            'number': installment.number,
            'amount': installment.amount,
            'due_at': installment.due_at,
            'paid_at': installment.paid_at,
            'outstanding': installment.amount - allocated,
        })
    return {
        'id': loan.id,
        'branch_id': loan.branch_id,
        'principal': loan.principal,
        'repayment_plan': loan.repayment_plan,
        'request_id': loan.request_id,
        'opened_at': loan.opened_at,
        'due_at': loan.due_at,
        'status': loan.status,
        'overdue_at': loan.overdue_at,
        'repaid_at': loan.repaid_at,
        'repaid_on_time': loan.repaid_on_time,
        'outstanding': loan_outstanding(loan),
        'installments': installments,
        'payments': [
            _payment_output(payment)
            for payment in loan.payments.select_related('branch').order_by('paid_at')
        ],
    }


def _check_request_idempotency(
    existing,
    *,
    expected_account_id: UUID | None = None,
    expected_loan_id: UUID | None = None,
    expected_branch_id: UUID,
    expected_amount: Decimal,
    expected_plan: str | None = None,
) -> None:
    matches = (
        existing.branch_id == expected_branch_id
        and existing.principal == expected_amount
        if expected_account_id is not None
        else existing.branch_id == expected_branch_id and existing.amount == expected_amount
    )
    if expected_account_id is not None:
        matches = matches and existing.account_id == expected_account_id
        matches = matches and existing.repayment_plan == expected_plan
    else:
        matches = matches and existing.loan_id == expected_loan_id
    if not matches:
        raise HttpError(409, 'Request ID was already used for a different operation')


@router.get('/customers', response=list[CustomerOutput], auth=django_auth)
def list_customers(request: HttpRequest):
    require_roles(request.user, *CREDIT_MANAGERS)
    return [
        {
            'id': customer.id,
            'full_name': customer.full_name,
            'phone': customer.phone,
            'current_limit': customer.credit_account.current_limit,
        }
        for customer in Customer.objects.filter(
            business_id=request.user.business_id,
        ).select_related('credit_account').order_by('full_name', 'id')
    ]


@router.post('/customers', response=CustomerOutput, auth=django_auth)
def create_customer(request: HttpRequest, payload: CustomerInput):
    require_csrf_token(request)
    require_roles(request.user, *CREDIT_MANAGERS)
    full_name = payload.full_name.strip()
    phone = payload.phone.strip()
    if not full_name or not phone:
        raise HttpError(400, 'Customer name and phone are required')
    with transaction.atomic():
        customer = Customer.objects.create(
            business=request.user.business,
            full_name=full_name,
            phone=phone,
            created_by=request.user,
        )
        account = CreditAccount.objects.create(
            business=request.user.business,
            customer=customer,
        )
    return {
        'id': customer.id,
        'full_name': customer.full_name,
        'phone': customer.phone,
        'current_limit': account.current_limit,
    }


@router.get(
    '/customers/{customer_id}/account',
    response=CreditSummaryOutput,
    auth=django_auth,
)
def get_customer_credit(request: HttpRequest, customer_id: UUID):
    require_roles(request.user, *CREDIT_MANAGERS)
    customer = _customer_for_business(customer_id, request.user.business_id)
    return credit_summary(customer.credit_account, timezone.now())


@router.get(
    '/customers/{customer_id}/loans',
    response=list[CreditLoanOutput],
    auth=django_auth,
)
def list_customer_loans(request: HttpRequest, customer_id: UUID):
    require_roles(request.user, *CREDIT_MANAGERS)
    customer = _customer_for_business(customer_id, request.user.business_id)
    loans = (
        customer.credit_account.loans
        .prefetch_related('installments__allocations', 'payments')
        .order_by('-opened_at', '-id')
    )
    return [_loan_output(loan) for loan in loans]


@router.post(
    '/customers/{customer_id}/loans',
    response=CreditLoanOutput,
    auth=django_auth,
)
def create_credit_loan(
    request: HttpRequest,
    customer_id: UUID,
    payload: CreditLoanInput,
):
    require_csrf_token(request)
    require_roles(request.user, *CREDIT_MANAGERS)
    customer = _customer_for_business(customer_id, request.user.business_id)
    branch = _branch_for_user(request, payload.branch_id)

    existing = CreditLoan.objects.filter(
        business_id=request.user.business_id,
        request_id=payload.request_id,
    ).first()
    if existing is not None:
        _check_request_idempotency(
            existing,
            expected_account_id=customer.credit_account.id,
            expected_branch_id=branch.id,
            expected_amount=payload.principal,
            expected_plan=payload.repayment_plan,
        )
        return _loan_output(existing)

    if payload.repayment_plan not in dict(CreditLoan.REPAYMENT_PLAN_CHOICES):
        raise HttpError(400, 'Invalid repayment plan')
    process_overdue_limit_reductions(
        customer.credit_account.id,
        branch,
    )
    try:
        loan = issue_loan(
            account=customer.credit_account,
            branch=branch,
            user=request.user,
            principal=payload.principal,
            repayment_plan=payload.repayment_plan,
            request_id=payload.request_id,
        )
    except CreditRuleViolation as exc:
        raise HttpError(400, str(exc)) from exc
    except IntegrityError as exc:
        existing = CreditLoan.objects.filter(
            business_id=request.user.business_id,
            request_id=payload.request_id,
        ).first()
        if existing is None:
            raise
        _check_request_idempotency(
            existing,
            expected_account_id=customer.credit_account.id,
            expected_branch_id=branch.id,
            expected_amount=payload.principal,
            expected_plan=payload.repayment_plan,
        )
        return _loan_output(existing)
    return _loan_output(loan)


@router.post(
    '/loans/{loan_id}/payments',
    response=CreditPaymentOutput,
    auth=django_auth,
)
def create_credit_payment(
    request: HttpRequest,
    loan_id: UUID,
    payload: CreditPaymentInput,
):
    require_csrf_token(request)
    require_roles(request.user, *CREDIT_MANAGERS)
    try:
        loan = CreditLoan.objects.select_related('account').get(
            id=loan_id,
            business_id=request.user.business_id,
        )
    except CreditLoan.DoesNotExist as exc:
        raise HttpError(404, 'Loan not found') from exc
    branch = _branch_for_user(request, payload.branch_id)

    existing = CreditPayment.objects.filter(
        business_id=request.user.business_id,
        request_id=payload.request_id,
    ).first()
    if existing is not None:
        _check_request_idempotency(
            existing,
            expected_loan_id=loan.id,
            expected_branch_id=branch.id,
            expected_amount=payload.amount,
        )
        return _payment_output(existing)

    process_overdue_limit_reductions(
        loan.account_id,
        branch,
    )
    try:
        payment = record_payment(
            loan=loan,
            branch=branch,
            user=request.user,
            amount=payload.amount,
            request_id=payload.request_id,
        )
    except CreditRuleViolation as exc:
        raise HttpError(400, str(exc)) from exc
    except IntegrityError as exc:
        existing = CreditPayment.objects.filter(
            business_id=request.user.business_id,
            request_id=payload.request_id,
        ).first()
        if existing is None:
            raise
        _check_request_idempotency(
            existing,
            expected_loan_id=loan.id,
            expected_branch_id=branch.id,
            expected_amount=payload.amount,
        )
        return _payment_output(existing)
    return _payment_output(payment)
