from datetime import date
from decimal import Decimal
from typing import TypedDict
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from accounts.models import User
from catalog.models import Product, ProductUnit
from organizations.models import Branch, Business
from sales.models import Sale, SaleLine

from .models import (
    InventoryBalance,
    InventoryMovement,
    StockCount,
    StockCountLine,
    StockBatch,
    StockReceipt,
    StockReceiptLine,
    StockTransfer,
    StockTransferLine,
)


BASE_QUANTITY_PRECISION = Decimal('0.000001')
COST_PRECISION = Decimal('0.0001')
LINE_TOTAL_PRECISION = Decimal('0.0000001')
MAX_INVENTORY_QUANTITY = Decimal('999999999999.999999')


class StockReceiptItemData(TypedDict):
    product_unit_id: UUID
    quantity: Decimal
    unit_cost: Decimal
    expiration_date: date | None


class StockCountItemData(TypedDict):
    product_id: UUID
    counted_quantity: Decimal


class StockTransferItemData(TypedDict):
    product_id: UUID
    quantity_base: Decimal
    expiration_date: date | None


class InventoryRuleViolation(Exception):
    pass


class InsufficientStockError(Exception):
    pass


class InventoryRequestConflict(Exception):
    pass


def _stock_batch_key(expiration_date: date | None) -> str:
    if expiration_date is None:
        return 'no-expiry'
    return f'expiry:{expiration_date.isoformat()}'


def _stock_batch_for_update(
    *,
    business: Business,
    branch: Branch,
    product: Product,
    expiration_date: date | None,
) -> StockBatch:
    batch_key = _stock_batch_key(expiration_date)
    batch, _ = StockBatch.objects.get_or_create(
        business=business,
        branch=branch,
        product=product,
        batch_key=batch_key,
        defaults={
            'expiration_date': expiration_date,
            'base_unit': product.base_unit,
            'on_hand': Decimal('0.000000'),
        },
    )
    batch = StockBatch.objects.select_for_update().get(id=batch.id)
    if batch.base_unit != product.base_unit:
        raise InventoryRuleViolation(
            'Product base unit changed after inventory was initialized'
        )
    return batch


def _stock_batches_for_update(
    *,
    business: Business,
    branch: Branch,
    product: Product,
) -> list[StockBatch]:
    batches = list(
        StockBatch.objects.select_for_update()
        .filter(
            business=business,
            branch=branch,
            product=product,
        )
        .order_by('expiration_date', 'id')
    )
    batches.sort(
        key=lambda batch: (
            batch.expiration_date is None,
            batch.expiration_date or date.max,
        )
    )
    return batches


def _apply_batch_delta(
    *,
    business: Business,
    branch: Branch,
    product: Product,
    quantity_delta: Decimal,
    expiration_date: date | None = None,
    allow_negative: bool = False,
) -> None:
    if quantity_delta > 0:
        batch = _stock_batch_for_update(
            business=business,
            branch=branch,
            product=product,
            expiration_date=expiration_date,
        )
        batch.on_hand += quantity_delta
        batch.save(update_fields=['on_hand', 'updated_at'])
        return

    if quantity_delta == 0:
        return

    remaining = -quantity_delta
    if expiration_date is not None:
        batch = _stock_batch_for_update(
            business=business,
            branch=branch,
            product=product,
            expiration_date=expiration_date,
        )
        if batch.on_hand < remaining and not allow_negative:
            raise InsufficientStockError(
                f'Insufficient stock for expiration date {expiration_date}'
            )
        batch.on_hand -= remaining
        batch.save(update_fields=['on_hand', 'updated_at'])
        return

    batches = _stock_batches_for_update(
        business=business,
        branch=branch,
        product=product,
    )
    for batch in batches:
        if remaining == 0:
            break
        take = min(batch.on_hand, remaining)
        if take <= 0:
            continue
        batch.on_hand -= take
        remaining -= take
        batch.save(update_fields=['on_hand', 'updated_at'])

    if remaining > 0:
        if not allow_negative:
            raise InsufficientStockError(
                f'Insufficient stock for {product.sku}'
            )
        batch = _stock_batch_for_update(
            business=business,
            branch=branch,
            product=product,
            expiration_date=None,
        )
        batch.on_hand -= remaining
        batch.save(update_fields=['on_hand', 'updated_at'])


def _set_batches_quantity(
    *,
    business: Business,
    branch: Branch,
    product: Product,
    target_quantity: Decimal,
) -> None:
    batches = _stock_batches_for_update(
        business=business,
        branch=branch,
        product=product,
    )
    if not batches:
        batches = [
            _stock_batch_for_update(
                business=business,
                branch=branch,
                product=product,
                expiration_date=None,
            )
        ]

    remaining = target_quantity
    for batch in batches:
        assigned = min(batch.on_hand, remaining)
        if assigned < 0:
            assigned = Decimal('0.000000')
        batch.on_hand = assigned
        remaining -= assigned
        batch.save(update_fields=['on_hand', 'updated_at'])

    if remaining > 0:
        no_expiry = next(
            (
                batch
                for batch in batches
                if batch.expiration_date is None
            ),
            None,
        )
        if no_expiry is None:
            no_expiry = _stock_batch_for_update(
                business=business,
                branch=branch,
                product=product,
                expiration_date=None,
            )
        no_expiry.on_hand += remaining
        no_expiry.save(update_fields=['on_hand', 'updated_at'])


@transaction.atomic
def record_stock_receipt(
    *,
    business: Business,
    branch: Branch,
    created_by: User,
    request_id: UUID,
    request_fingerprint: str,
    supplier_name: str,
    supplier_reference: str,
    items: list[StockReceiptItemData],
) -> StockReceipt:
    existing = StockReceipt.objects.filter(
        business=business,
        request_id=request_id,
    ).first()
    if existing is not None:
        if existing.request_fingerprint != request_fingerprint:
            raise InventoryRequestConflict(
                'Request ID was already used for a different stock receipt'
            )
        return existing

    product_unit_ids = [item['product_unit_id'] for item in items]
    if len(set(product_unit_ids)) != len(product_unit_ids):
        raise InventoryRuleViolation(
            'A product unit can only appear once in a stock receipt'
        )

    product_units = {
        product_unit.id: product_unit
        for product_unit in ProductUnit.objects.filter(
            business=business,
            id__in=product_unit_ids,
            product__business=business,
        ).select_related('product')
    }
    if len(product_units) != len(product_unit_ids):
        raise InventoryRuleViolation(
            'One or more product units were not found in this business'
        )

    product_ids = {unit.product_id for unit in product_units.values()}
    products = {
        product.id: product
        for product in Product.objects.select_for_update()
        .filter(
            business=business,
            id__in=product_ids,
        )
        .order_by('id')
    }
    if len(products) != len(product_ids):
        raise InventoryRuleViolation(
            'One or more products were not found in this business'
        )
    if any(not product.is_active for product in products.values()):
        raise InventoryRuleViolation('Cannot receive stock for an inactive product')

    balances = {
        balance.product_id: balance
        for balance in InventoryBalance.objects.select_for_update()
        .filter(
            business=business,
            branch=branch,
            product_id__in=product_ids,
        )
        .order_by('product_id')
    }
    for product_id in sorted(product_ids):
        if product_id not in balances:
            product = products[product_id]
            balance, _ = InventoryBalance.objects.get_or_create(
                business=business,
                branch=branch,
                product=product,
                defaults={'base_unit': product.base_unit},
            )
            balances[product_id] = InventoryBalance.objects.select_for_update().get(
                id=balance.id
            )

    receipt = StockReceipt.objects.create(
        business=business,
        branch=branch,
        supplier_name=supplier_name,
        supplier_reference=supplier_reference,
        request_id=request_id,
        request_fingerprint=request_fingerprint,
        created_by=created_by,
    )
    for line_number, item in enumerate(items, start=1):
        product_unit = product_units[item['product_unit_id']]
        product = products[product_unit.product_id]
        balance = balances[product.id]
        quantity = item['quantity']
        received_unit_cost = item['unit_cost']
        quantity_base = (quantity * product_unit.factor).quantize(
            BASE_QUANTITY_PRECISION
        )
        base_unit_cost = (
            received_unit_cost / product_unit.factor
        ).quantize(COST_PRECISION)
        line_total = (quantity * received_unit_cost).quantize(
            LINE_TOTAL_PRECISION
        )

        if balance.base_unit != product.base_unit:
            raise InventoryRuleViolation(
                'Product base unit changed after inventory was initialized'
            )
        new_balance = balance.on_hand + quantity_base
        if new_balance > MAX_INVENTORY_QUANTITY:
            raise InventoryRuleViolation('Received quantity exceeds inventory limits')

        receipt_line = StockReceiptLine.objects.create(
            business=business,
            receipt=receipt,
            product=product,
            product_unit=product_unit,
            line_number=line_number,
            sku=product.sku,
            product_name=product.name,
            unit_name=product_unit.name,
            base_unit=product.base_unit,
            unit_factor=product_unit.factor,
            quantity=quantity,
            quantity_base=quantity_base,
            received_unit_cost=received_unit_cost,
            base_unit_cost=base_unit_cost,
            line_total=line_total,
            expiration_date=item['expiration_date'],
        )
        balance.on_hand = new_balance
        balance.save(update_fields=['on_hand', 'updated_at'])
        _apply_batch_delta(
            business=business,
            branch=branch,
            product=product,
            quantity_delta=quantity_base,
            expiration_date=item['expiration_date'],
        )
        InventoryMovement.objects.create(
            business=business,
            balance=balance,
            branch=branch,
            product=product,
            movement_type=InventoryMovement.RECEIPT,
            quantity_delta=quantity_base,
            balance_after=new_balance,
            base_unit=product.base_unit,
            reason=f'Stock receipt {receipt.id}',
            receipt_line=receipt_line,
            created_by=created_by,
        )
    return receipt


@transaction.atomic
def create_stock_count_draft(
    *,
    business: Business,
    branch: Branch,
    created_by: User,
    request_id: UUID,
    request_fingerprint: str,
    note: str,
) -> StockCount:
    existing = StockCount.objects.filter(
        business=business,
        request_id=request_id,
    ).first()
    if existing is not None:
        if existing.request_fingerprint != request_fingerprint:
            raise InventoryRequestConflict(
                'Request ID was already used for a different stock count'
            )
        return existing

    products = list(
        Product.objects.filter(
            business=business,
            is_active=True,
        ).order_by('sku', 'id')
    )
    if not products:
        raise InventoryRuleViolation('There are no active products to count')

    count = StockCount.objects.create(
        business=business,
        branch=branch,
        note=note,
        request_id=request_id,
        request_fingerprint=request_fingerprint,
        created_by=created_by,
    )
    StockCountLine.objects.bulk_create(
        [
            StockCountLine(
                business=business,
                count=count,
                product=product,
                line_number=line_number,
                sku=product.sku,
                product_name=product.name,
                base_unit=product.base_unit,
            )
            for line_number, product in enumerate(products, start=1)
        ]
    )
    return count


@transaction.atomic
def update_stock_count_lines(
    *,
    business: Business,
    count_id: UUID,
    items: list[StockCountItemData],
) -> StockCount:
    count = StockCount.objects.select_for_update().get(
        id=count_id,
        business=business,
    )
    if count.status != StockCount.DRAFT:
        raise InventoryRuleViolation('Only draft stock counts can be edited')

    product_ids = [item['product_id'] for item in items]
    if len(set(product_ids)) != len(product_ids):
        raise InventoryRuleViolation(
            'A product can only appear once in a stock count update'
        )

    lines = {
        line.product_id: line
        for line in StockCountLine.objects.select_for_update().filter(
            count=count,
        )
    }
    if any(product_id not in lines for product_id in product_ids):
        raise InventoryRuleViolation(
            'One or more products are not part of this stock count'
        )

    for item in items:
        counted_quantity = item['counted_quantity']
        if counted_quantity < 0:
            raise InventoryRuleViolation('Counted quantity cannot be negative')
        if counted_quantity > MAX_INVENTORY_QUANTITY:
            raise InventoryRuleViolation('Counted quantity exceeds inventory limits')
        line = lines[item['product_id']]
        line.counted_quantity = counted_quantity.quantize(BASE_QUANTITY_PRECISION)
        line.save(update_fields=['counted_quantity', 'updated_at'])
    return count


@transaction.atomic
def post_stock_count(
    *,
    business: Business,
    count_id: UUID,
    posted_by: User,
) -> StockCount:
    count = (
        StockCount.objects.select_for_update()
        .select_related('branch')
        .get(id=count_id, business=business)
    )
    if count.status == StockCount.POSTED:
        return count

    lines = list(
        StockCountLine.objects.select_for_update()
        .filter(count=count)
        .order_by('line_number')
    )
    if not lines:
        raise InventoryRuleViolation('Stock count has no products to post')
    if any(line.counted_quantity is None for line in lines):
        raise InventoryRuleViolation(
            'All active products must be counted before posting'
        )

    product_ids = {line.product_id for line in lines}
    products = {
        product.id: product
        for product in Product.objects.select_for_update()
        .filter(
            business=business,
            id__in=product_ids,
        )
        .order_by('id')
    }
    if len(products) != len(product_ids):
        raise InventoryRuleViolation(
            'One or more products were not found in this business'
        )
    for line in lines:
        if products[line.product_id].base_unit != line.base_unit:
            raise InventoryRuleViolation(
                'Product base unit changed after the stock count was drafted'
            )

    balances = {
        balance.product_id: balance
        for balance in InventoryBalance.objects.select_for_update()
        .filter(
            business=business,
            branch=count.branch,
            product_id__in=product_ids,
        )
        .order_by('product_id')
    }
    for product_id in sorted(product_ids):
        if product_id not in balances:
            product = products[product_id]
            balance, _ = InventoryBalance.objects.get_or_create(
                business=business,
                branch=count.branch,
                product=product,
                defaults={'base_unit': product.base_unit},
            )
            balances[product_id] = InventoryBalance.objects.select_for_update().get(
                id=balance.id
            )

    for line in lines:
        product = products[line.product_id]
        balance = balances[product.id]
        if balance.base_unit != product.base_unit:
            raise InventoryRuleViolation(
                'Product base unit changed after inventory was initialized'
            )
        counted_quantity = line.counted_quantity
        if InventoryMovement.objects.filter(balance=balance).exists():
            movement_type = InventoryMovement.ADJUSTMENT
            system_quantity = balance.on_hand
            variance = (counted_quantity - system_quantity).quantize(
                BASE_QUANTITY_PRECISION
            )
        else:
            movement_type = InventoryMovement.OPENING
            system_quantity = Decimal('0.000000')
            variance = counted_quantity

        line.system_quantity = system_quantity
        line.variance = variance
        line.save(update_fields=['system_quantity', 'variance', 'updated_at'])

        if movement_type == InventoryMovement.OPENING or variance != 0:
            balance.on_hand = counted_quantity
            balance.save(update_fields=['on_hand', 'updated_at'])
            _set_batches_quantity(
                business=business,
                branch=count.branch,
                product=product,
                target_quantity=counted_quantity,
            )
            InventoryMovement.objects.create(
                business=business,
                balance=balance,
                branch=count.branch,
                product=product,
                movement_type=movement_type,
                quantity_delta=variance,
                balance_after=counted_quantity,
                base_unit=product.base_unit,
                reason=f'Stock count {count.id}',
                request_id=line.id,
                stock_count_line=line,
                created_by=posted_by,
            )

    count.status = StockCount.POSTED
    count.posted_by = posted_by
    count.posted_at = timezone.now()
    count.save(update_fields=['status', 'posted_by', 'posted_at', 'updated_at'])
    return count


def _check_request_matches(
    movement: InventoryMovement,
    *,
    branch_id: UUID,
    product_id: UUID,
    movement_type: str,
    quantity_delta: Decimal,
    reason: str,
) -> None:
    if (
        movement.branch_id != branch_id
        or movement.product_id != product_id
        or movement.movement_type != movement_type
        or movement.quantity_delta != quantity_delta
        or movement.reason != reason
    ):
        raise InventoryRequestConflict(
            'Request ID was already used for a different inventory movement'
        )


@transaction.atomic
def record_manual_movement(
    *,
    business: Business,
    branch: Branch,
    product_id: UUID,
    created_by: User,
    movement_type: str,
    quantity_delta: Decimal,
    reason: str,
    request_id: UUID,
) -> InventoryMovement:
    if movement_type not in (
        InventoryMovement.OPENING,
        InventoryMovement.ADJUSTMENT,
    ):
        raise InventoryRuleViolation('Invalid inventory movement type')
    if quantity_delta == 0 and movement_type != InventoryMovement.OPENING:
        raise InventoryRuleViolation('Inventory movement quantity cannot be zero')
    if movement_type == InventoryMovement.OPENING and quantity_delta < 0:
        raise InventoryRuleViolation('Opening stock quantity must be positive')

    existing = InventoryMovement.objects.filter(
        business=business,
        request_id=request_id,
    ).first()
    if existing is not None:
        _check_request_matches(
            existing,
            branch_id=branch.id,
            product_id=product_id,
            movement_type=movement_type,
            quantity_delta=quantity_delta,
            reason=reason,
        )
        return existing

    try:
        product = Product.objects.select_for_update().get(
            id=product_id,
            business=business,
            is_active=True,
        )
    except Product.DoesNotExist as exc:
        raise InventoryRuleViolation('Product is not active in this business') from exc

    balance, _ = InventoryBalance.objects.get_or_create(
        business=business,
        branch=branch,
        product=product,
        defaults={'base_unit': product.base_unit},
    )
    balance = InventoryBalance.objects.select_for_update().get(id=balance.id)

    existing = InventoryMovement.objects.filter(
        business=business,
        request_id=request_id,
    ).first()
    if existing is not None:
        _check_request_matches(
            existing,
            branch_id=branch.id,
            product_id=product.id,
            movement_type=movement_type,
            quantity_delta=quantity_delta,
            reason=reason,
        )
        return existing

    if balance.base_unit != product.base_unit:
        raise InventoryRuleViolation(
            'Product base unit changed after inventory was initialized'
        )
    if movement_type == InventoryMovement.OPENING and (
        InventoryMovement.objects.filter(balance=balance).exists()
    ):
        raise InventoryRuleViolation(
            'Opening stock was already recorded; use an adjustment instead'
        )
    if movement_type == InventoryMovement.ADJUSTMENT and not (
        InventoryMovement.objects.filter(
            balance=balance,
            movement_type=InventoryMovement.OPENING,
        ).exists()
    ):
        raise InventoryRuleViolation(
            'Record opening stock before making adjustments'
        )

    new_balance = balance.on_hand + quantity_delta
    if new_balance < 0:
        raise InsufficientStockError(
            f'Adjustment would make stock negative; current stock is '
            f'{balance.on_hand} {balance.base_unit}'
        )

    balance.on_hand = new_balance
    balance.save(update_fields=['on_hand', 'updated_at'])
    _apply_batch_delta(
        business=business,
        branch=branch,
        product=product,
        quantity_delta=quantity_delta,
    )
    return InventoryMovement.objects.create(
        business=business,
        balance=balance,
        branch=branch,
        product=product,
        movement_type=movement_type,
        quantity_delta=quantity_delta,
        balance_after=new_balance,
        base_unit=product.base_unit,
        reason=reason,
        request_id=request_id,
        created_by=created_by,
    )


@transaction.atomic
def record_stock_transfer(
    *,
    business: Business,
    source_branch: Branch,
    destination_branch: Branch,
    created_by: User,
    request_id: UUID,
    request_fingerprint: str,
    items: list[StockTransferItemData],
) -> StockTransfer:
    existing = StockTransfer.objects.filter(
        business=business,
        request_id=request_id,
    ).first()
    if existing is not None:
        if existing.request_fingerprint != request_fingerprint:
            raise InventoryRequestConflict(
                'Request ID was already used for a different stock transfer'
            )
        return existing

    if source_branch.id == destination_branch.id:
        raise InventoryRuleViolation(
            'Source and destination branches must be different'
        )
    if (
        source_branch.business_id != business.id
        or destination_branch.business_id != business.id
    ):
        raise InventoryRuleViolation(
            'Transfer branches must belong to this business'
        )

    item_keys = [
        (
            item['product_id'],
            _stock_batch_key(item['expiration_date']),
        )
        for item in items
    ]
    if len(set(item_keys)) != len(item_keys):
        raise InventoryRuleViolation(
            'A product and expiration date can only appear once in a stock transfer'
        )

    product_ids = {item['product_id'] for item in items}
    products = {
        product.id: product
        for product in Product.objects.select_for_update()
        .filter(
            business=business,
            id__in=product_ids,
            is_active=True,
        )
        .order_by('id')
    }
    if len(products) != len(product_ids):
        raise InventoryRuleViolation(
            'One or more products are not active in this business'
        )

    source_balances = {
        balance.product_id: balance
        for balance in InventoryBalance.objects.select_for_update()
        .filter(
            business=business,
            branch=source_branch,
            product_id__in=product_ids,
        )
        .order_by('product_id')
    }
    destination_balances = {
        balance.product_id: balance
        for balance in InventoryBalance.objects.select_for_update()
        .filter(
            business=business,
            branch=destination_branch,
            product_id__in=product_ids,
        )
        .order_by('product_id')
    }
    for product_id in sorted(product_ids):
        if product_id not in destination_balances:
            product = products[product_id]
            balance, _ = InventoryBalance.objects.get_or_create(
                business=business,
                branch=destination_branch,
                product=product,
                defaults={'base_unit': product.base_unit},
            )
            destination_balances[product_id] = (
                InventoryBalance.objects.select_for_update().get(id=balance.id)
            )

    transfer = StockTransfer.objects.create(
        business=business,
        source_branch=source_branch,
        destination_branch=destination_branch,
        request_id=request_id,
        request_fingerprint=request_fingerprint,
        created_by=created_by,
    )

    for line_number, item in enumerate(items, start=1):
        product = products[item['product_id']]
        quantity_base = item['quantity_base'].quantize(BASE_QUANTITY_PRECISION)
        expiration_date = item['expiration_date']
        batch_key = _stock_batch_key(expiration_date)

        source_balance = source_balances.get(product.id)
        if source_balance is None:
            raise InsufficientStockError(
                f'Insufficient stock for {product.sku}'
            )
        destination_balance = destination_balances[product.id]
        if (
            source_balance.base_unit != product.base_unit
            or destination_balance.base_unit != product.base_unit
        ):
            raise InventoryRuleViolation(
                'Product base unit changed after inventory was initialized'
            )

        source_batch = (
            StockBatch.objects.select_for_update()
            .filter(
                business=business,
                branch=source_branch,
                product=product,
                batch_key=batch_key,
            )
            .first()
        )
        if source_batch is None or source_batch.on_hand < quantity_base:
            raise InsufficientStockError(
                f'Insufficient stock for {product.sku}'
            )
        destination_batch = _stock_batch_for_update(
            business=business,
            branch=destination_branch,
            product=product,
            expiration_date=expiration_date,
        )

        source_new_balance = source_balance.on_hand - quantity_base
        destination_new_balance = destination_balance.on_hand + quantity_base
        if source_new_balance < 0:
            raise InsufficientStockError(
                f'Insufficient stock for {product.sku}'
            )
        if destination_new_balance > MAX_INVENTORY_QUANTITY:
            raise InventoryRuleViolation(
                'Destination quantity exceeds inventory limits'
            )

        source_balance.on_hand = source_new_balance
        source_balance.save(update_fields=['on_hand', 'updated_at'])
        destination_balance.on_hand = destination_new_balance
        destination_balance.save(update_fields=['on_hand', 'updated_at'])
        source_batch.on_hand -= quantity_base
        source_batch.save(update_fields=['on_hand', 'updated_at'])
        destination_batch.on_hand += quantity_base
        destination_batch.save(update_fields=['on_hand', 'updated_at'])

        transfer_line = StockTransferLine.objects.create(
            business=business,
            transfer=transfer,
            product=product,
            line_number=line_number,
            sku=product.sku,
            product_name=product.name,
            base_unit=product.base_unit,
            quantity_base=quantity_base,
            expiration_date=expiration_date,
            batch_key=batch_key,
        )
        InventoryMovement.objects.create(
            business=business,
            balance=source_balance,
            branch=source_branch,
            product=product,
            movement_type=InventoryMovement.TRANSFER,
            quantity_delta=-quantity_base,
            balance_after=source_new_balance,
            base_unit=product.base_unit,
            reason=f'Stock transfer {transfer.id}',
            request_id=request_id,
            transfer_line=transfer_line,
            created_by=created_by,
        )
        InventoryMovement.objects.create(
            business=business,
            balance=destination_balance,
            branch=destination_branch,
            product=product,
            movement_type=InventoryMovement.TRANSFER,
            quantity_delta=quantity_base,
            balance_after=destination_new_balance,
            base_unit=product.base_unit,
            reason=f'Stock transfer {transfer.id}',
            transfer_line=transfer_line,
            created_by=created_by,
        )

    return transfer


@transaction.atomic
def deduct_sale_stock(sale: Sale, *, allow_negative: bool = False) -> bool:
    lines = list(
        SaleLine.objects.select_related('product_unit')
        .filter(sale=sale)
        .order_by('product_unit__product_id', 'line_number')
    )
    product_ids = {line.product_unit.product_id for line in lines}
    products = {
        product.id: product
        for product in Product.objects.select_for_update()
        .filter(
            business_id=sale.business_id,
            id__in=product_ids,
        )
        .order_by('id')
    }

    required_by_product: dict[UUID, Decimal] = {}
    quantity_by_line: dict[UUID, Decimal] = {}
    for line in lines:
        product = products.get(line.product_unit.product_id)
        if product is None or (not product.is_active and not allow_negative):
            raise InventoryRuleViolation(
                'Product is no longer active; sale was not completed'
            )
        if product.base_unit != line.base_unit:
            raise InventoryRuleViolation(
                'Product base unit changed during checkout; sale was not completed'
            )
        quantity = (line.quantity * line.unit_factor).quantize(
            BASE_QUANTITY_PRECISION
        )
        quantity_by_line[line.id] = quantity
        required_by_product[product.id] = (
            required_by_product.get(product.id, Decimal('0.000000')) + quantity
        )

    balances = {
        balance.product_id: balance
        for balance in InventoryBalance.objects.select_for_update()
        .filter(
            business_id=sale.business_id,
            branch_id=sale.branch_id,
            product_id__in=required_by_product,
        )
        .order_by('product_id')
    }
    oversold = False
    for product_id, required in required_by_product.items():
        product = products[product_id]
        balance = balances.get(product_id)
        available = balance.on_hand if balance is not None else Decimal('0.000000')
        base_unit = balance.base_unit if balance is not None else product.base_unit
        if balance is not None and balance.base_unit != product.base_unit:
            raise InventoryRuleViolation(
                'Product base unit changed after inventory was initialized'
            )
        if available < required and not allow_negative:
            raise InsufficientStockError(
                f'Insufficient stock for {product.sku}: {available} '
                f'{base_unit} available, {required} {base_unit} requested'
            )
        if available < required:
            oversold = True
        if balance is None:
            raise InventoryRuleViolation(
                f'Opening stock has not been recorded for {product.sku}'
            )

    for line in lines:
        product = products[line.product_unit.product_id]
        balance = balances[product.id]
        quantity = quantity_by_line[line.id]
        balance.on_hand -= quantity
        _apply_batch_delta(
            business=sale.business,
            branch=sale.branch,
            product=product,
            quantity_delta=-quantity,
            allow_negative=allow_negative,
        )
        InventoryMovement.objects.create(
            business=sale.business,
            balance=balance,
            branch=sale.branch,
            product=product,
            movement_type=InventoryMovement.SALE,
            quantity_delta=-quantity,
            balance_after=balance.on_hand,
            base_unit=line.base_unit,
            reason=(
                f'Offline sale {sale.id}'
                if sale.is_offline
                else f'Sale {sale.id}'
            ),
            sale_line=line,
            created_by=sale.cashier,
        )

    for balance in balances.values():
        balance.save(update_fields=['on_hand', 'updated_at'])
    return oversold
