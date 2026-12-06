from calendar import monthrange
from datetime import timedelta
from decimal import Decimal, ROUND_DOWN
from uuid import UUID

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from catalog.credit import (
    has_paid_required_utang,
    increased_utang_limit,
    reduced_utang_limit,
)

from .models import (
    CreditAccount,
    CreditInstallment,
    CreditLimitAdjustment,
    CreditLoan,
    CreditPayment,
    CreditPaymentAllocation,
)


CENT = Decimal('0.01')


class CreditRuleViolation(Exception):
    pass


def next_calendar_month(value):
    local_value = timezone.localtime(value)
    year = local_value.year + (1 if local_value.month == 12 else 0)
    month = 1 if local_value.month == 12 else local_value.month + 1
    day = min(local_value.day, monthrange(year, month)[1])
    return local_value.replace(year=year, month=month, day=day)


def installment_schedule(
    principal: Decimal,
    repayment_plan: str,
    opened_at,
) -> list[tuple[int, Decimal, object]]:
    if repayment_plan == CreditLoan.FULL_MONTH:
        return [(1, principal, next_calendar_month(opened_at))]
    if repayment_plan != CreditLoan.FOUR_WEEKLY:
        raise CreditRuleViolation('Invalid repayment plan')

    installment_amount = (principal / Decimal('4')).quantize(
        CENT,
        rounding=ROUND_DOWN,
    )
    amounts = [installment_amount] * 3
    amounts.append(principal - sum(amounts))
    return [
        (number, amount, opened_at + timedelta(days=7 * number))
        for number, amount in enumerate(amounts, start=1)
    ]


def loan_outstanding(loan: CreditLoan) -> Decimal:
    paid = loan.payments.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    return loan.principal - paid


def account_active_loans(account: CreditAccount):
    return CreditLoan.objects.filter(account=account, status=CreditLoan.OPEN)


def account_outstanding(account: CreditAccount) -> Decimal:
    loans = list(account_active_loans(account))
    return sum((loan_outstanding(loan) for loan in loans), Decimal('0.00'))


def _loan_has_missed_installment(loan: CreditLoan, at) -> bool:
    return loan.installments.filter(paid_at__isnull=True, due_at__lt=at).exists()


def has_overdue_balance(account: CreditAccount, at) -> bool:
    loans = account_active_loans(account)
    for loan in loans:
        if loan.overdue_at is not None or _loan_has_missed_installment(loan, at):
            if loan_outstanding(loan) > 0:
                return True
    return False


def apply_overdue_limit_reductions(
    account: CreditAccount,
    branch,
    at,
) -> None:
    loans = list(
        CreditLoan.objects.select_for_update()
        .filter(
            account=account,
            status=CreditLoan.OPEN,
            overdue_at__isnull=True,
        )
        .order_by('opened_at', 'id')
    )
    for loan in loans:
        missed_installment = loan.installments.filter(
            paid_at__isnull=True,
            due_at__lt=at,
        ).order_by('due_at', 'number').first()
        if missed_installment is None:
            continue

        previous_limit = account.current_limit
        account.current_limit = reduced_utang_limit(previous_limit)
        account.save(update_fields=['current_limit', 'updated_at'])
        loan.overdue_at = missed_installment.due_at
        loan.save(update_fields=['overdue_at', 'updated_at'])
        CreditLimitAdjustment.objects.create(
            business=account.business,
            account=account,
            loan=loan,
            branch=branch,
            kind=CreditLimitAdjustment.OVERDUE_DECREASE,
            previous_limit=previous_limit,
            new_limit=account.current_limit,
        )


@transaction.atomic
def process_overdue_limit_reductions(
    account_id,
    branch,
    at=None,
) -> None:
    account = CreditAccount.objects.select_for_update().get(id=account_id)
    apply_overdue_limit_reductions(
        account,
        branch,
        at or timezone.now(),
    )


def projected_credit_limit(account: CreditAccount, at) -> Decimal:
    projected = account.current_limit
    pending_overdue_count = 0
    loans = account_active_loans(account).filter(overdue_at__isnull=True)
    for loan in loans:
        if _loan_has_missed_installment(loan, at):
            pending_overdue_count += 1
    for _ in range(pending_overdue_count):
        projected = reduced_utang_limit(projected)
    return projected


def credit_summary(account: CreditAccount, at) -> dict:
    active_loans = list(account_active_loans(account))
    principal_total = sum(
        (loan.principal for loan in active_loans),
        Decimal('0.00'),
    )
    paid_total = sum(
        (
            loan.payments.aggregate(total=Sum('amount'))['total']
            or Decimal('0.00')
            for loan in active_loans
        ),
        Decimal('0.00'),
    )
    outstanding = sum(
        (loan_outstanding(loan) for loan in active_loans),
        Decimal('0.00'),
    )
    overdue_balance = sum(
        (
            loan_outstanding(loan)
            for loan in active_loans
            if loan.overdue_at is not None or _loan_has_missed_installment(loan, at)
        ),
        Decimal('0.00'),
    )
    limit = projected_credit_limit(account, at)
    gate_satisfied = has_paid_required_utang(principal_total, paid_total)
    eligible = overdue_balance == 0 and gate_satisfied and limit > outstanding
    return {
        'current_limit': limit,
        'outstanding_balance': outstanding,
        'available_limit': max(Decimal('0.00'), limit - outstanding),
        'eligible_to_borrow': eligible,
        'repayment_gate_satisfied': gate_satisfied,
        'overdue_balance': overdue_balance,
    }


@transaction.atomic
def issue_loan(
    account: CreditAccount,
    branch,
    user,
    principal: Decimal,
    repayment_plan: str,
    request_id: UUID,
    opened_at=None,
) -> CreditLoan:
    account = CreditAccount.objects.select_for_update().get(id=account.id)
    opened_at = opened_at or timezone.now()

    open_loans = list(account_active_loans(account))
    if has_overdue_balance(account, opened_at):
        raise CreditRuleViolation(
            'Pay the full remaining balance of overdue loans before borrowing again'
        )

    principal_total = sum(
        (loan.principal for loan in open_loans),
        Decimal('0.00'),
    )
    paid_total = sum(
        (
            loan.payments.aggregate(total=Sum('amount'))['total']
            or Decimal('0.00')
            for loan in open_loans
        ),
        Decimal('0.00'),
    )
    if not has_paid_required_utang(principal_total, paid_total):
        raise CreditRuleViolation(
            'Pay at least 75% of outstanding loan principal before borrowing again'
        )

    outstanding = sum(
        (loan_outstanding(loan) for loan in open_loans),
        Decimal('0.00'),
    )
    if principal > account.current_limit - outstanding:
        raise CreditRuleViolation('Loan amount exceeds the available utang limit')

    schedule = installment_schedule(principal, repayment_plan, opened_at)
    loan = CreditLoan.objects.create(
        business=account.business,
        account=account,
        branch=branch,
        principal=principal,
        repayment_plan=repayment_plan,
        request_id=request_id,
        opened_at=opened_at,
        due_at=schedule[-1][2],
        created_by=user,
    )
    CreditInstallment.objects.bulk_create(
        [
            CreditInstallment(
                business=account.business,
                loan=loan,
                branch=branch,
                number=number,
                amount=amount,
                due_at=due_at,
            )
            for number, amount, due_at in schedule
        ]
    )
    return loan


@transaction.atomic
def record_payment(
    loan: CreditLoan,
    branch,
    user,
    amount: Decimal,
    request_id: UUID,
    paid_at=None,
) -> CreditPayment:
    account = CreditAccount.objects.select_for_update().get(id=loan.account_id)
    loan = CreditLoan.objects.select_for_update().get(id=loan.id)
    paid_at = paid_at or timezone.now()

    outstanding = loan_outstanding(loan)
    if loan.status != CreditLoan.OPEN or outstanding <= 0:
        raise CreditRuleViolation('Loan has already been paid')
    if amount > outstanding:
        raise CreditRuleViolation('Payment exceeds the remaining loan balance')

    payment = CreditPayment.objects.create(
        business=account.business,
        loan=loan,
        branch=branch,
        request_id=request_id,
        amount=amount,
        paid_at=paid_at,
        recorded_by=user,
    )
    remaining = amount
    installments = list(
        loan.installments.select_for_update().order_by('number')
    )
    for installment in installments:
        already_allocated = (
            installment.allocations.aggregate(total=Sum('amount'))['total']
            or Decimal('0.00')
        )
        due = installment.amount - already_allocated
        if due <= 0 or remaining <= 0:
            continue
        allocation_amount = min(due, remaining)
        CreditPaymentAllocation.objects.create(
            business=account.business,
            payment=payment,
            installment=installment,
            branch=branch,
            amount=allocation_amount,
        )
        remaining -= allocation_amount
        if allocation_amount == due:
            installment.paid_at = paid_at
            installment.save(update_fields=['paid_at', 'updated_at'])

    if remaining != 0:
        raise RuntimeError('Payment could not be fully allocated to installments')

    if loan_outstanding(loan) == 0:
        loan.status = CreditLoan.PAID
        loan.repaid_at = paid_at
        loan.repaid_on_time = all(
            installment.paid_at is not None
            and installment.paid_at <= installment.due_at
            for installment in installments
        )
        if loan.repaid_on_time:
            previous_limit = account.current_limit
            account.current_limit = increased_utang_limit(
                previous_limit,
                loan_repaid_on_time=True,
            )
            account.save(update_fields=['current_limit', 'updated_at'])
            CreditLimitAdjustment.objects.create(
                business=account.business,
                account=account,
                loan=loan,
                branch=branch,
                kind=CreditLimitAdjustment.ON_TIME_INCREASE,
                previous_limit=previous_limit,
                new_limit=account.current_limit,
            )
        loan.save(
            update_fields=[
                'status',
                'repaid_at',
                'repaid_on_time',
                'updated_at',
            ]
        )
    return payment
