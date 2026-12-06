from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from catalog.credit import INITIAL_UTANG_LIMIT
from core.models import BusinessModel


class Customer(BusinessModel):
    full_name = models.CharField(max_length=200)
    phone = models.CharField(max_length=32)
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='created_customers',
    )

    class Meta:
        indexes = [
            models.Index(fields=['business', 'full_name']),
            models.Index(fields=['business', 'phone']),
        ]


class CreditAccount(BusinessModel):
    customer = models.OneToOneField(
        Customer,
        on_delete=models.PROTECT,
        related_name='credit_account',
    )
    current_limit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=INITIAL_UTANG_LIMIT,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(current_limit__gte=0),
                name='credit_account_limit_nonnegative',
            ),
        ]


class CreditLoan(BusinessModel):
    FULL_MONTH = 'one_month_full_payment'
    FOUR_WEEKLY = 'four_weekly_installments'
    REPAYMENT_PLAN_CHOICES = [
        (FULL_MONTH, 'Full payment within one month'),
        (FOUR_WEEKLY, 'Four weekly installments'),
    ]

    OPEN = 'open'
    PAID = 'paid'
    STATUS_CHOICES = [(OPEN, 'Open'), (PAID, 'Paid')]

    account = models.ForeignKey(
        CreditAccount,
        on_delete=models.PROTECT,
        related_name='loans',
    )
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='credit_loans',
    )
    principal = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    repayment_plan = models.CharField(
        max_length=40,
        choices=REPAYMENT_PLAN_CHOICES,
    )
    request_id = models.UUIDField()
    opened_at = models.DateTimeField(default=timezone.now)
    due_at = models.DateTimeField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    overdue_at = models.DateTimeField(null=True, blank=True)
    repaid_at = models.DateTimeField(null=True, blank=True)
    repaid_on_time = models.BooleanField(null=True, blank=True)
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='created_credit_loans',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'request_id'],
                name='unique_credit_loan_request',
            ),
            models.CheckConstraint(
                condition=Q(principal__gt=0),
                name='credit_loan_principal_positive',
            ),
        ]


class CreditInstallment(BusinessModel):
    loan = models.ForeignKey(
        CreditLoan,
        on_delete=models.PROTECT,
        related_name='installments',
    )
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='credit_installments',
    )
    number = models.PositiveSmallIntegerField()
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    due_at = models.DateTimeField()
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['loan', 'number'],
                name='unique_credit_installment_number',
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='credit_installment_amount_positive',
            ),
        ]


class CreditPayment(BusinessModel):
    loan = models.ForeignKey(
        CreditLoan,
        on_delete=models.PROTECT,
        related_name='payments',
    )
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='credit_payments',
    )
    request_id = models.UUIDField()
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    paid_at = models.DateTimeField(default=timezone.now)
    recorded_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='recorded_credit_payments',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'request_id'],
                name='unique_credit_payment_request',
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='credit_payment_amount_positive',
            ),
        ]


class CreditPaymentAllocation(BusinessModel):
    payment = models.ForeignKey(
        CreditPayment,
        on_delete=models.PROTECT,
        related_name='allocations',
    )
    installment = models.ForeignKey(
        CreditInstallment,
        on_delete=models.PROTECT,
        related_name='allocations',
    )
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='credit_payment_allocations',
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['payment', 'installment'],
                name='unique_payment_installment_allocation',
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='credit_allocation_amount_positive',
            ),
        ]


class CreditLimitAdjustment(BusinessModel):
    ON_TIME_INCREASE = 'on_time_increase'
    OVERDUE_DECREASE = 'overdue_decrease'
    KIND_CHOICES = [
        (ON_TIME_INCREASE, 'On-time repayment increase'),
        (OVERDUE_DECREASE, 'Overdue decrease'),
    ]

    account = models.ForeignKey(
        CreditAccount,
        on_delete=models.PROTECT,
        related_name='limit_adjustments',
    )
    loan = models.ForeignKey(
        CreditLoan,
        on_delete=models.PROTECT,
        related_name='limit_adjustments',
    )
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='credit_limit_adjustments',
    )
    kind = models.CharField(max_length=24, choices=KIND_CHOICES)
    previous_limit = models.DecimalField(max_digits=12, decimal_places=2)
    new_limit = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['loan', 'kind'],
                name='unique_credit_limit_adjustment_per_loan',
            ),
            models.CheckConstraint(
                condition=Q(previous_limit__gte=0) & Q(new_limit__gte=0),
                name='credit_limits_nonnegative',
            ),
        ]
