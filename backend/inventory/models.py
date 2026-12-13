from decimal import Decimal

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
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['branch', 'product'],
                name='unique_inventory_branch_product',
            ),
        ]


class StockReceipt(BusinessModel):
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='stock_receipts',
    )
    supplier_name = models.CharField(max_length=200, blank=True)
    supplier_reference = models.CharField(max_length=100, blank=True)
    request_id = models.UUIDField()
    request_fingerprint = models.CharField(max_length=64)
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='stock_receipts',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'request_id'],
                name='unique_stock_receipt_request',
            ),
        ]


class StockReceiptLine(BusinessModel):
    receipt = models.ForeignKey(
        StockReceipt,
        on_delete=models.PROTECT,
        related_name='items',
    )
    product = models.ForeignKey(
        'catalog.Product',
        on_delete=models.PROTECT,
        related_name='stock_receipt_lines',
    )
    product_unit = models.ForeignKey(
        'catalog.ProductUnit',
        on_delete=models.PROTECT,
        related_name='stock_receipt_lines',
    )
    line_number = models.PositiveSmallIntegerField()
    sku = models.CharField(max_length=100)
    product_name = models.CharField(max_length=300)
    unit_name = models.CharField(max_length=100)
    base_unit = models.CharField(max_length=10)
    unit_factor = models.DecimalField(max_digits=12, decimal_places=3)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    quantity_base = models.DecimalField(max_digits=24, decimal_places=6)
    received_unit_cost = models.DecimalField(max_digits=12, decimal_places=4)
    base_unit_cost = models.DecimalField(max_digits=16, decimal_places=4)
    line_total = models.DecimalField(max_digits=24, decimal_places=7)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['receipt', 'line_number'],
                name='unique_stock_receipt_line_number',
            ),
            models.CheckConstraint(
                condition=(
                    Q(unit_factor__gt=0)
                    & Q(quantity__gt=0)
                    & Q(quantity_base__gt=0)
                    & Q(received_unit_cost__gte=0)
                    & Q(base_unit_cost__gte=0)
                    & Q(line_total__gte=0)
                ),
                name='stock_receipt_line_values_valid',
            ),
        ]


class InventoryMovement(BusinessModel):
    OPENING = 'opening'
    ADJUSTMENT = 'adjustment'
    SALE = 'sale'
    RECEIPT = 'receipt'
    MOVEMENT_TYPE_CHOICES = [
        (OPENING, 'Opening stock'),
        (ADJUSTMENT, 'Stock adjustment'),
        (SALE, 'Sale'),
        (RECEIPT, 'Stock receipt'),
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
    receipt_line = models.OneToOneField(
        StockReceiptLine,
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
                condition=(
                    Q(
                        movement_type='opening',
                        quantity_delta__gte=0,
                        request_id__isnull=False,
                        sale_line__isnull=True,
                        receipt_line__isnull=True,
                    )
                    | (
                        Q(
                            movement_type='adjustment',
                            request_id__isnull=False,
                            sale_line__isnull=True,
                            receipt_line__isnull=True,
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
                        receipt_line__isnull=True,
                    )
                    | Q(
                        movement_type='receipt',
                        quantity_delta__gt=0,
                        request_id__isnull=True,
                        sale_line__isnull=True,
                        receipt_line__isnull=False,
                    )
                ),
                name='inventory_movement_fields_valid',
            ),
        ]
