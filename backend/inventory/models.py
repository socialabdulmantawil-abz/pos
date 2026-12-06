from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import BusinessModel


class InventoryBalance(BusinessModel):
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='inventory_balances',
    )
    product = models.ForeignKey(
        'catalog.Product',
        on_delete=models.PROTECT,
        related_name='inventory_balances',
    )
    base_unit = models.CharField(max_length=10)
    on_hand = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        default=Decimal('0.000000'),
        validators=[MinValueValidator(Decimal('0.000000'))],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['branch', 'product'],
                name='unique_inventory_branch_product',
            ),
            models.CheckConstraint(
                condition=Q(on_hand__gte=0),
                name='inventory_on_hand_nonnegative',
            ),
        ]


class InventoryMovement(BusinessModel):
    OPENING = 'opening'
    ADJUSTMENT = 'adjustment'
    SALE = 'sale'
    MOVEMENT_TYPE_CHOICES = [
        (OPENING, 'Opening stock'),
        (ADJUSTMENT, 'Stock adjustment'),
        (SALE, 'Sale'),
    ]

    balance = models.ForeignKey(
        InventoryBalance,
        on_delete=models.PROTECT,
        related_name='movements',
    )
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='inventory_movements',
    )
    product = models.ForeignKey(
        'catalog.Product',
        on_delete=models.PROTECT,
        related_name='inventory_movements',
    )
    movement_type = models.CharField(max_length=12, choices=MOVEMENT_TYPE_CHOICES)
    quantity_delta = models.DecimalField(max_digits=18, decimal_places=6)
    balance_after = models.DecimalField(max_digits=18, decimal_places=6)
    base_unit = models.CharField(max_length=10)
    reason = models.CharField(max_length=200, blank=True)
    request_id = models.UUIDField(null=True, blank=True)
    sale_line = models.OneToOneField(
        'sales.SaleLine',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='inventory_movement',
    )
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='inventory_movements',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'request_id'],
                condition=Q(request_id__isnull=False),
                name='unique_inventory_movement_request',
            ),
            models.UniqueConstraint(
                fields=['business', 'branch', 'product'],
                condition=Q(movement_type='opening'),
                name='unique_inventory_opening',
            ),
            models.CheckConstraint(
                condition=Q(balance_after__gte=0),
                name='inventory_movement_balance_nonnegative',
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        movement_type='opening',
                        quantity_delta__gte=0,
                        request_id__isnull=False,
                        sale_line__isnull=True,
                    )
                    | (
                        Q(
                            movement_type='adjustment',
                            request_id__isnull=False,
                            sale_line__isnull=True,
                        )
                        & (
                            Q(quantity_delta__gt=0)
                            | Q(quantity_delta__lt=0)
                        )
                    )
                    | Q(
                        movement_type='sale',
                        quantity_delta__lt=0,
                        request_id__isnull=True,
                        sale_line__isnull=False,
                    )
                ),
                name='inventory_movement_fields_valid',
            ),
        ]
