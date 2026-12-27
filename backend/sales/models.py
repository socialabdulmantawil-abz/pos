from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from core.models import BusinessModel


class Sale(BusinessModel):
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='sales',
    )
    cashier = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='cash_sales',
    )
    request_id = models.UUIDField()
    sold_at = models.DateTimeField(default=timezone.now)
    total = models.DecimalField(max_digits=20, decimal_places=2)
    cash_received = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    change_due = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    is_offline = models.BooleanField(default=False)
    oversold = models.BooleanField(default=False)
    discount_beneficiary_type = models.CharField(
        max_length=12,
        blank=True,
        default='',
    )
    discount_beneficiary_key = models.CharField(
        max_length=64,
        blank=True,
        default='',
    )
    discount_beneficiary_last4 = models.CharField(
        max_length=4,
        blank=True,
        default='',
    )
    request_fingerprint = models.CharField(
        max_length=64,
        blank=True,
        default='',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'request_id'],
                name='unique_sale_request',
            ),
            models.CheckConstraint(
                condition=Q(total__gt=0),
                name='sale_total_positive',
            ),
            models.CheckConstraint(
                condition=Q(cash_received__gte=0),
                name='sale_cash_received_nonnegative',
            ),
            models.CheckConstraint(
                condition=Q(change_due__gte=0)
                & Q(cash_received__gte=F('change_due')),
                name='sale_change_within_cash',
            ),
        ]


class SaleLine(BusinessModel):
    RETAIL = 'retail'
    WHOLESALE = 'wholesale'
    PRICE_TIER_CHOICES = [
        (RETAIL, 'Retail'),
        (WHOLESALE, 'Wholesale'),
    ]

    sale = models.ForeignKey(
        Sale,
        on_delete=models.PROTECT,
        related_name='items',
    )
    product_unit = models.ForeignKey(
        'catalog.ProductUnit',
        on_delete=models.PROTECT,
        related_name='sale_lines',
    )
    line_number = models.PositiveSmallIntegerField()
    sku = models.CharField(max_length=100)
    product_name = models.CharField(max_length=300)
    unit_name = models.CharField(max_length=100)
    base_unit = models.CharField(max_length=10)
    unit_factor = models.DecimalField(max_digits=12, decimal_places=3)
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
    )
    price_tier = models.CharField(max_length=10, choices=PRICE_TIER_CHOICES)
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    gross_line_total = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    discount_type = models.CharField(max_length=20, default='none')
    discount_amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    line_total = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['sale', 'line_number'],
                name='unique_sale_line_number',
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name='sale_line_quantity_positive',
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gt=0),
                name='sale_line_price_positive',
            ),
            models.CheckConstraint(
                condition=Q(gross_line_total__gt=0),
                name='sale_line_gross_total_positive',
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__gte=0)
                & Q(discount_amount__lt=F('gross_line_total')),
                name='sale_line_discount_valid',
            ),
            models.CheckConstraint(
                condition=Q(line_total__gt=0),
                name='sale_line_total_positive',
            ),
            models.CheckConstraint(
                condition=Q(
                    line_total=F('gross_line_total') - F('discount_amount')
                ),
                name='sale_line_net_matches_discount',
            ),
        ]


class SalePayment(BusinessModel):
    CASH = 'cash'
    EWALLET = 'e_wallet'
    GCASH = 'gcash'
    MAYA = 'maya'
    CARD = 'card'
    METHOD_CHOICES = [
        (CASH, 'Cash'),
        (EWALLET, 'E-wallet'),
        (GCASH, 'GCash'),
        (MAYA, 'Maya'),
        (CARD, 'Card'),
    ]

    sale = models.ForeignKey(
        Sale,
        on_delete=models.PROTECT,
        related_name='payments',
    )
    method = models.CharField(max_length=12, choices=METHOD_CHOICES)
    amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    reference = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['sale', 'method'],
                name='unique_sale_payment_method',
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='sale_payment_amount_positive',
            ),
            models.CheckConstraint(
                condition=(
                    Q(method='cash', reference='')
                    | Q(method='e_wallet', reference__gt='')
                    | Q(method='gcash', reference__gt='')
                    | Q(method='maya', reference__gt='')
                    | Q(method='card')
                ),
                name='sale_payment_reference_valid',
            ),
        ]


class DiscountUsage(BusinessModel):
    beneficiary_key = models.CharField(max_length=64)
    week_start = models.DateField()
    eligible_spend = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    discount_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'beneficiary_key', 'week_start'],
                name='unique_discount_usage_per_beneficiary_week',
            ),
            models.CheckConstraint(
                condition=Q(eligible_spend__gte=0)
                & Q(eligible_spend__lte=2500),
                name='bnpc_eligible_spend_weekly_cap',
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__gte=0)
                & Q(discount_amount__lte=125),
                name='bnpc_discount_weekly_cap',
            ),
        ]
