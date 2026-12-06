from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import BusinessModel
from organizations.models import Branch


class Category(BusinessModel):
    name = models.CharField(max_length=200)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'name'],
                name='unique_category_name_per_business',
            ),
        ]


class Product(BusinessModel):
    VATABLE = 'vatable'
    EXEMPT = 'exempt'
    VAT_STATUS_CHOICES = [(VATABLE, 'Vatable'), (EXEMPT, 'Exempt')]

    DISCOUNT_NONE = 'none'
    DISCOUNT_BNPC_5 = 'bnpc_5'
    DISCOUNT_STATUTORY_20 = 'statutory_20'
    DISCOUNT_TYPE_CHOICES = [
        (DISCOUNT_NONE, 'None'),
        (DISCOUNT_BNPC_5, 'BNPC 5 percent'),
        (DISCOUNT_STATUTORY_20, 'Statutory 20 percent'),
    ]

    sku = models.CharField(max_length=100)
    name = models.CharField(max_length=300)
    name_fil = models.CharField(max_length=300, blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    base_unit = models.CharField(max_length=10)
    sold_by_weight = models.BooleanField(default=False)
    vat_status = models.CharField(
        max_length=10,
        choices=VAT_STATUS_CHOICES,
        default=VATABLE,
    )
    discount_type = models.CharField(
        max_length=20,
        choices=DISCOUNT_TYPE_CHOICES,
        default=DISCOUNT_NONE,
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'sku'],
                name='unique_product_sku_per_business',
            ),
        ]


class ProductUnit(BusinessModel):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='units')
    name = models.CharField(max_length=100)
    factor = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(0.001)],
    )
    is_base = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['product', 'name'],
                name='unique_unit_name_per_product',
            ),
            models.UniqueConstraint(
                fields=['product'],
                condition=Q(is_base=True),
                name='one_base_unit_per_product',
            ),
            models.CheckConstraint(
                condition=Q(factor__gt=0),
                name='product_unit_factor_positive',
            ),
        ]


class Barcode(BusinessModel):
    product_unit = models.ForeignKey(
        ProductUnit,
        on_delete=models.CASCADE,
        related_name='barcodes',
    )
    code = models.TextField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'code'],
                name='unique_barcode_per_business',
            ),
        ]


class Price(BusinessModel):
    RETAIL = 'retail'
    WHOLESALE = 'wholesale'
    TIER_CHOICES = [(RETAIL, 'Retail'), (WHOLESALE, 'Wholesale')]

    product_unit = models.ForeignKey(
        ProductUnit,
        on_delete=models.PROTECT,
        related_name='prices',
    )
    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='price_overrides',
    )
    tier = models.CharField(max_length=10, choices=TIER_CHOICES)
    min_qty = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(0.001)],
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    effective_from = models.DateTimeField()
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='created_prices',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    'business',
                    'product_unit',
                    'branch',
                    'tier',
                    'min_qty',
                    'effective_from',
                ],
                name='unique_price_version',
            ),
            models.CheckConstraint(
                condition=Q(min_qty__gt=0),
                name='price_min_qty_positive',
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name='price_amount_positive',
            ),
        ]


class UnitCost(BusinessModel):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='costs')
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        validators=[MinValueValidator(0)],
    )
    effective_from = models.DateTimeField()
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='created_unit_costs',
    )

# Create your models here.
