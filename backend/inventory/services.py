from decimal import Decimal
from typing import TypedDict
from uuid import UUID

from django.db import transaction

from accounts.models import User
from catalog.models import Product, ProductUnit
from organizations.models import Branch, Business
from sales.models import Sale, SaleLine

from .models import (
    InventoryBalance,
    InventoryMovement,
    StockReceipt,
    StockReceiptLine,
)


BASE_QUANTITY_PRECISION = Decimal('0.000001')
COST_PRECISION = Decimal('0.0001')
LINE_TOTAL_PRECISION = Decimal('0.0000001')
MAX_INVENTORY_QUANTITY = Decimal('999999999999.999999')


class StockReceiptItemData(TypedDict):
    product_unit_id: UUID
    quantity: Decimal
    unit_cost: Decimal


class InventoryRuleViolation(Exception):
    pass


class InsufficientStockError(Exception):
    pass


class InventoryRequestConflict(Exception):
    pass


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
        )
        balance.on_hand = new_balance
        balance.save(update_fields=['on_hand', 'updated_at'])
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
