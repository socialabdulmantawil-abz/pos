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
    expiration_date = models.DateField(null=True, blank=True)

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


class StockCount(BusinessModel):
    DRAFT = 'draft'
    POSTED = 'posted'
    STATUS_CHOICES = [
        (DRAFT, 'Draft'),
        (POSTED, 'Posted'),
    ]

    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='stock_counts',
    )
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=DRAFT,
    )
    note = models.CharField(max_length=200, blank=True)
    request_id = models.UUIDField()
    request_fingerprint = models.CharField(max_length=64)
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='stock_counts',
    )
    posted_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='posted_stock_counts',
    )
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'request_id'],
                name='unique_stock_count_request',
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status='draft',
                        posted_by__isnull=True,
                        posted_at__isnull=True,
                    )
                    | Q(
                        status='posted',
                        posted_by__isnull=False,
                        posted_at__isnull=False,
                    )
                ),
                name='stock_count_status_fields_valid',
            ),
        ]


class StockCountLine(BusinessModel):
    count = models.ForeignKey(
        StockCount,
        on_delete=models.PROTECT,
        related_name='items',
    )
    product = models.ForeignKey(
        'catalog.Product',
        on_delete=models.PROTECT,
        related_name='stock_count_lines',
    )
    line_number = models.PositiveSmallIntegerField()
    sku = models.CharField(max_length=100)
    product_name = models.CharField(max_length=300)
    base_unit = models.CharField(max_length=10)
    counted_quantity = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        null=True,
        blank=True,
    )
    system_quantity = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        null=True,
        blank=True,
    )
    variance = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['count', 'line_number'],
                name='unique_stock_count_line_number',
            ),
            models.UniqueConstraint(
                fields=['count', 'product'],
                name='unique_stock_count_product',
            ),
            models.CheckConstraint(
                condition=(
                    Q(counted_quantity__isnull=True)
                    | Q(counted_quantity__gte=0)
                ),
                name='stock_count_line_counted_nonnegative',
            ),
        ]


class StockBatch(BusinessModel):
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='stock_batches',
    )
    product = models.ForeignKey(
        'catalog.Product',
        on_delete=models.PROTECT,
        related_name='stock_batches',
    )
    expiration_date = models.DateField(null=True, blank=True)
    batch_key = models.CharField(max_length=20)
    base_unit = models.CharField(max_length=10)
    on_hand = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        default=Decimal('0.000000'),
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'branch', 'product', 'batch_key'],
                name='unique_stock_batch',
            ),
        ]


class StockTransfer(BusinessModel):
    source_branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='source_stock_transfers',
    )
    destination_branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        related_name='destination_stock_transfers',
    )
    request_id = models.UUIDField()
    request_fingerprint = models.CharField(max_length=64)
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='stock_transfers',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'request_id'],
                name='unique_stock_transfer_request',
            ),
        ]


class StockTransferLine(BusinessModel):
    transfer = models.ForeignKey(
        StockTransfer,
        on_delete=models.PROTECT,
        related_name='items',
    )
    product = models.ForeignKey(
        'catalog.Product',
        on_delete=models.PROTECT,
        related_name='stock_transfer_lines',
    )
    line_number = models.PositiveSmallIntegerField()
    sku = models.CharField(max_length=100)
    product_name = models.CharField(max_length=300)
    base_unit = models.CharField(max_length=10)
    quantity_base = models.DecimalField(max_digits=18, decimal_places=6)
    expiration_date = models.DateField(null=True, blank=True)
    batch_key = models.CharField(max_length=20)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['transfer', 'line_number'],
                name='unique_stock_transfer_line_number',
            ),
            models.UniqueConstraint(
                fields=['transfer', 'product', 'batch_key'],
                name='unique_stock_transfer_product_batch',
            ),
            models.CheckConstraint(
                condition=Q(quantity_base__gt=0),
                name='stock_transfer_line_quantity_positive',
            ),
        ]


class InventoryMovement(BusinessModel):
    OPENING = 'opening'
    ADJUSTMENT = 'adjustment'
    SALE = 'sale'
    RECEIPT = 'receipt'
    TRANSFER = 'transfer'
    MOVEMENT_TYPE_CHOICES = [
        (OPENING, 'Opening stock'),
        (ADJUSTMENT, 'Stock adjustment'),
        (SALE, 'Sale'),
        (RECEIPT, 'Stock receipt'),
        (TRANSFER, 'Stock transfer'),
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
    stock_count_line = models.OneToOneField(
        StockCountLine,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='inventory_movement',
    )
    transfer_line = models.ForeignKey(
        StockTransferLine,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='inventory_movements',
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
                        stock_count_line__isnull=True,
                    )
                    | Q(
                        movement_type='receipt',
                        quantity_delta__gt=0,
                        request_id__isnull=True,
                        sale_line__isnull=True,
                        receipt_line__isnull=False,
                        stock_count_line__isnull=True,
                    )
                    | Q(
                        movement_type='transfer',
                        quantity_delta__gt=0,
                        transfer_line__isnull=False,
                        sale_line__isnull=True,
                        receipt_line__isnull=True,
                        stock_count_line__isnull=True,
                    )
                    | Q(
                        movement_type='transfer',
                        quantity_delta__lt=0,
                        transfer_line__isnull=False,
                        sale_line__isnull=True,
                        receipt_line__isnull=True,
                        stock_count_line__isnull=True,
                    )
                ),
                name='inventory_movement_fields_valid',
            ),
        ]
