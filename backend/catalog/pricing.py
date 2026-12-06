from collections.abc import Iterable
from decimal import Decimal, ROUND_HALF_UP
from typing import TypedDict
from uuid import UUID

from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from .discounts import (
    BNPC_DISCOUNT_RATE,
    BNPC_WEEKLY_DISCOUNT_LIMIT,
    BNPC_WEEKLY_SPEND_LIMIT,
    STATUTORY_DISCOUNT_RATE,
)
from .models import Price, Product, ProductUnit


WHOLESALE_MIN_QUANTITY = Decimal('25')
OFFLINE_CATALOG_SALT = 'pos.offline-catalog.v1'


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
    discount_type: str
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
            discount_type=unit.product.discount_type,
            quantity=quantity,
            price_tier=tier,
            unit_price=price.amount,
            line_total=line_total,
        ))

    return lines, total


def build_offline_catalog(
    business_id: UUID,
    branch_id: UUID,
    *,
    issued_at=None,
) -> dict:
    issued_at = issued_at or timezone.now()
    products = list(
        Product.objects.filter(
            business_id=business_id,
            is_active=True,
        ).order_by('sku', 'id')
    )
    product_ids = [product.id for product in products]
    units = list(
        ProductUnit.objects.filter(
            business_id=business_id,
            product_id__in=product_ids,
        ).order_by('product_id', 'name', 'id')
    )
    unit_ids = [unit.id for unit in units]
    prices = list(
        Price.objects.filter(
            business_id=business_id,
            product_unit_id__in=unit_ids,
            effective_from__lte=issued_at,
        ).filter(
            Q(branch_id=branch_id) | Q(branch__isnull=True)
        ).order_by('product_unit_id', '-min_qty', '-effective_from')
    )
    prices_by_unit: dict[UUID, list[dict]] = {}
    for price in prices:
        prices_by_unit.setdefault(price.product_unit_id, []).append({
            'branch_id': str(price.branch_id) if price.branch_id else None,
            'tier': price.tier,
            'min_qty': str(price.min_qty),
            'amount': str(price.amount),
            'effective_from': price.effective_from.isoformat(),
        })

    units_by_product: dict[UUID, list[dict]] = {}
    for unit in units:
        units_by_product.setdefault(unit.product_id, []).append({
            'id': str(unit.id),
            'name': unit.name,
            'factor': str(unit.factor),
            'is_base': unit.is_base,
            'prices': prices_by_unit.get(unit.id, []),
        })

    return {
        'business_id': str(business_id),
        'branch_id': str(branch_id),
        'issued_at': issued_at.isoformat(),
        'discount_policy': {
            'bnpc_5': {
                'rate': str(BNPC_DISCOUNT_RATE),
                'weekly_eligible_spend_limit': str(BNPC_WEEKLY_SPEND_LIMIT),
                'weekly_discount_limit': str(BNPC_WEEKLY_DISCOUNT_LIMIT),
                'week_starts': 'monday',
                'time_zone': 'Asia/Manila',
                'offline_allowed': False,
            },
            'statutory_20': {
                'rate': str(STATUTORY_DISCOUNT_RATE),
                'offline_allowed': True,
            },
        },
        'products': [
            {
                'id': str(product.id),
                'sku': product.sku,
                'name': product.name,
                'base_unit': product.base_unit,
                'discount_type': product.discount_type,
                'units': units_by_product.get(product.id, []),
            }
            for product in products
        ],
    }


def quote_checkout_items_from_catalog(
    catalog: dict,
    branch_id: UUID,
    items: Iterable[tuple[UUID, Decimal]],
) -> tuple[list[CheckoutQuoteLine], Decimal]:
    quantities = aggregate_checkout_quantities(items)
    units: dict[UUID, tuple[dict, dict]] = {}
    for product in catalog.get('products', []):
        for unit in product.get('units', []):
            units[UUID(unit['id'])] = (product, unit)

    if len(units.keys() & quantities.keys()) != len(quantities):
        raise ProductUnitNotFoundError

    lines = []
    total = Decimal('0.00')
    for unit_id, quantity in quantities.items():
        product, unit = units[unit_id]
        prices = [
            price for price in unit['prices']
            if Decimal(price['min_qty']) <= quantity
        ]
        branch_prices = [
            price for price in prices
            if price['branch_id'] == str(branch_id)
        ]
        common_prices = [
            price for price in prices
            if price['branch_id'] is None
        ]
        prices = branch_prices + common_prices
        prices.sort(key=lambda price: price['effective_from'], reverse=True)
        prices.sort(key=lambda price: Decimal(price['min_qty']), reverse=True)
        prices.sort(key=lambda price: price['branch_id'] != str(branch_id))

        selected = None
        tier = Price.RETAIL
        if quantity >= WHOLESALE_MIN_QUANTITY:
            selected = next(
                (
                    price for price in prices
                    if price['tier'] == Price.WHOLESALE
                    and Decimal(price['min_qty']) >= WHOLESALE_MIN_QUANTITY
                ),
                None,
            )
            if selected is not None:
                tier = Price.WHOLESALE
        if selected is None:
            selected = next(
                (price for price in prices if price['tier'] == Price.RETAIL),
                None,
            )
        if selected is None:
            raise PriceNotFoundError(
                f"No effective price is configured for {product['sku']}"
            )

        unit_price = Decimal(selected['amount'])
        line_total = calculate_line_total(quantity, unit_price)
        total += line_total
        lines.append(CheckoutQuoteLine(
            product_unit_id=unit_id,
            sku=product['sku'],
            product_name=product['name'],
            unit_name=unit['name'],
            base_unit=product['base_unit'],
            unit_factor=Decimal(unit['factor']),
            discount_type=product['discount_type'],
            quantity=quantity,
            price_tier=tier,
            unit_price=unit_price,
            line_total=line_total,
        ))

    return lines, total
