from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from .models import Price, ProductUnit


WHOLESALE_MIN_QUANTITY = Decimal('25')


class PriceNotFoundError(Exception):
    pass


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
