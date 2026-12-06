from decimal import Decimal
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from accounts.models import User
from catalog.pricing import CheckoutQuoteLine
from inventory.services import deduct_sale_stock
from organizations.models import Branch, Business

from .models import Sale, SaleLine


@transaction.atomic
def record_cash_sale(
    *,
    business: Business,
    branch: Branch,
    cashier: User,
    request_id: UUID,
    lines: list[CheckoutQuoteLine],
    total: Decimal,
    cash_received: Decimal,
) -> Sale:
    sale = Sale.objects.create(
        business=business,
        branch=branch,
        cashier=cashier,
        request_id=request_id,
        sold_at=timezone.now(),
        total=total,
        cash_received=cash_received,
        change_due=cash_received - total,
    )
    SaleLine.objects.bulk_create(
        [
            SaleLine(
                business=business,
                sale=sale,
                product_unit_id=line['product_unit_id'],
                line_number=line_number,
                sku=line['sku'],
                product_name=line['product_name'],
                unit_name=line['unit_name'],
                base_unit=line['base_unit'],
                unit_factor=line['unit_factor'],
                quantity=line['quantity'],
                price_tier=line['price_tier'],
                unit_price=line['unit_price'],
                line_total=line['line_total'],
            )
            for line_number, line in enumerate(lines, start=1)
        ]
    )
    deduct_sale_stock(sale)
    return sale
