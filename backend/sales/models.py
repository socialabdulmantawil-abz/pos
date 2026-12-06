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
    cash_received = models.DecimalField(max_digits=20, decimal_places=2)
    change_due = models.DecimalField(max_digits=20, decimal_places=2)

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
                condition=Q(cash_received__gte=F('total')),
                name='sale_cash_covers_total',
            ),
            models.CheckConstraint(
                condition=Q(change_due__gte=0)
                & Q(cash_received=F('total') + F('change_due')),
                name='sale_change_matches_cash',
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
                condition=Q(line_total__gt=0),
                name='sale_line_total_positive',
            ),
        ]
