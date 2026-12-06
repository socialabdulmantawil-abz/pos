from collections.abc import Iterable
from decimal import Decimal, ROUND_HALF_UP
from typing import TypedDict
from uuid import UUID

from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from .models import Price, ProductUnit


WHOLESALE_MIN_QUANTITY = Decimal('25')


class PriceNotFoundError(Exception):
    pass


class ProductUnitNotFoundError(Exception):
    pass


class CheckoutQuoteLine(TypedDict):
    product_unit_id: UUID
    sku: str
    product_name: str
    unit_name: str
    base_unit: str
    unit_factor: Decimal
    quantity: Decimal
    price_tier: str
    unit_price: Decimal
    line_total: Decimal


def quote_unit_price(
    unit: ProductUnit,
    branch_id: UUID,
    quantity: Decimal,
) -> tuple[Price, str]:
    now = timezone.now()
    common_prices = Price.objects.filter(
        business_id=unit.business_id,
        product_unit=unit,
        min_qty__lte=quantity,
        effective_from__lte=now,
    ).filter(
        Q(branch_id=branch_id) | Q(branch__isnull=True)
    ).order_by(
        Case(
            When(branch_id=branch_id, then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        ),
        '-min_qty',
        '-effective_from',
    )

    if quantity >= WHOLESALE_MIN_QUANTITY:
        wholesale_price = common_prices.filter(
            tier=Price.WHOLESALE,
            min_qty__gte=WHOLESALE_MIN_QUANTITY,
        ).first()
        if wholesale_price is not None:
            return wholesale_price, Price.WHOLESALE

    retail_price = common_prices.filter(tier=Price.RETAIL).first()
    if retail_price is not None:
        return retail_price, Price.RETAIL
    raise PriceNotFoundError


def calculate_line_total(quantity: Decimal, unit_price: Decimal) -> Decimal:
    return (quantity * unit_price).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def aggregate_checkout_quantities(
    items: Iterable[tuple[UUID, Decimal]],
) -> dict[UUID, Decimal]:
    quantities: dict[UUID, Decimal] = {}
    for product_unit_id, quantity in items:
        quantities[product_unit_id] = (
            quantities.get(product_unit_id, Decimal('0')) + quantity
        )
    return quantities


def quote_checkout_items(
    business_id: UUID,
    branch_id: UUID,
    items: Iterable[tuple[UUID, Decimal]],
) -> tuple[list[CheckoutQuoteLine], Decimal]:
    quantities = aggregate_checkout_quantities(items)

    units = {
        unit.id: unit
        for unit in ProductUnit.objects.select_related('product').filter(
            id__in=quantities,
            business_id=business_id,
            product__business_id=business_id,
            product__is_active=True,
        )
    }
    if len(units) != len(quantities):
        raise ProductUnitNotFoundError

    lines = []
    total = Decimal('0.00')
    for unit_id, quantity in quantities.items():
        unit = units[unit_id]
        try:
            price, tier = quote_unit_price(unit, branch_id, quantity)
        except PriceNotFoundError as exc:
            raise PriceNotFoundError(
                f'No effective price is configured for {unit.product.sku}'
            ) from exc
        line_total = calculate_line_total(quantity, price.amount)
        total += line_total
        lines.append(CheckoutQuoteLine(
            product_unit_id=unit.id,
            sku=unit.product.sku,
            product_name=unit.product.name,
            unit_name=unit.name,
            base_unit=unit.product.base_unit,
            unit_factor=unit.factor,
            quantity=quantity,
            price_tier=tier,
            unit_price=price.amount,
            line_total=line_total,
        ))

    return lines, total
