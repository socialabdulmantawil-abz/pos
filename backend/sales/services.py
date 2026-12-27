import hashlib
import json
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from accounts.models import User
from catalog.discounts import (
    BNPC_DISCOUNT_RATE,
    BNPC_WEEKLY_DISCOUNT_LIMIT,
    BNPC_WEEKLY_SPEND_LIMIT,
    STATUTORY_DISCOUNT_RATE,
)
from catalog.models import Product
from catalog.pricing import CheckoutQuoteLine
from inventory.services import deduct_sale_stock
from organizations.models import Branch, Business

from .discounts import (
    bnpc_week_start,
)
from .models import DiscountUsage, Sale, SaleLine, SalePayment


CENT = Decimal('0.01')
BNPC_RATE = BNPC_DISCOUNT_RATE
STATUTORY_RATE = STATUTORY_DISCOUNT_RATE


class SaleRuleViolation(Exception):
    pass


def validate_sale_payments(
    payments: list[dict],
    *,
    total: Decimal,
) -> tuple[Decimal, Decimal]:
    if not payments or len(payments) > 2:
        raise SaleRuleViolation('Provide one or two payment tenders')

    methods = [payment['method'] for payment in payments]
    if len(set(methods)) != len(methods):
        raise SaleRuleViolation('Each payment method may appear only once')
    non_cash_methods = {
        SalePayment.EWALLET,
        SalePayment.GCASH,
        SalePayment.MAYA,
        SalePayment.CARD,
    }
    if any(method not in (SalePayment.CASH, *non_cash_methods) for method in methods):
        raise SaleRuleViolation('Unsupported payment method')

    cash_received = Decimal('0.00')
    non_cash_received = Decimal('0.00')
    total_received = Decimal('0.00')
    for payment in payments:
        amount = Decimal(payment['amount']).quantize(CENT)
        if amount <= 0:
            raise SaleRuleViolation('Payment amount must be positive')
        reference = payment.get('reference', '').strip()
        if payment['method'] in non_cash_methods:
            if payment['method'] in {
                SalePayment.EWALLET,
                SalePayment.GCASH,
                SalePayment.MAYA,
            } and not reference:
                raise SaleRuleViolation('E-wallet payments require a reference')
            non_cash_received += amount
        elif reference:
            raise SaleRuleViolation('Cash payments cannot have a reference')
        else:
            cash_received += amount
        total_received += amount

    if non_cash_received > total:
        raise SaleRuleViolation('Non-cash payments cannot exceed the sale total')
    if total_received < total:
        raise SaleRuleViolation('Payments must cover the sale total')

    change_due = total_received - total
    if change_due > cash_received:
        raise SaleRuleViolation('Change due cannot exceed the cash tender')
    return cash_received, change_due


def sale_request_fingerprint(
    *,
    branch_id: UUID,
    quantities: dict[UUID, Decimal],
    payments: list[dict],
    beneficiary_type: str,
    beneficiary_key: str,
    is_offline: bool,
    sold_at=None,
    catalog_token: str = '',
) -> str:
    payload = {
        'branch_id': str(branch_id),
        'quantities': sorted(
            (str(unit_id), str(quantity))
            for unit_id, quantity in quantities.items()
        ),
        'payments': sorted(
            (
                payment['method'],
                str(Decimal(payment['amount']).quantize(CENT)),
                payment.get('reference', '').strip(),
            )
            for payment in payments
        ),
        'beneficiary_type': beneficiary_type,
        'beneficiary_key': beneficiary_key,
        'is_offline': is_offline,
        'sold_at': sold_at.isoformat() if sold_at is not None else None,
        'catalog_token_hash': (
            hashlib.sha256(catalog_token.encode()).hexdigest()
            if catalog_token
            else ''
        ),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    ).hexdigest()


def _discounted_lines(
    lines: list[CheckoutQuoteLine],
    *,
    business: Business,
    beneficiary_key: str,
    sold_at,
    is_offline: bool,
) -> tuple[list[dict], DiscountUsage | None, Decimal, Decimal]:
    has_bnpc_items = any(
        line['discount_type'] == Product.DISCOUNT_BNPC_5
        for line in lines
    )
    has_statutory_items = any(
        line['discount_type'] == Product.DISCOUNT_STATUTORY_20
        for line in lines
    )
    if beneficiary_key and not (has_bnpc_items or has_statutory_items):
        raise SaleRuleViolation('No items in this sale qualify for a discount')
    if is_offline and beneficiary_key and has_bnpc_items:
        raise SaleRuleViolation(
            'The weekly capped discount requires an online connection'
        )

    usage = None
    remaining_spend = Decimal('0.00')
    remaining_discount = Decimal('0.00')
    if beneficiary_key and has_bnpc_items and not is_offline:
        usage, _ = DiscountUsage.objects.get_or_create(
            business=business,
            beneficiary_key=beneficiary_key,
            week_start=bnpc_week_start(sold_at),
        )
        usage = DiscountUsage.objects.select_for_update().get(id=usage.id)
        remaining_spend = (
            BNPC_WEEKLY_SPEND_LIMIT - usage.eligible_spend
        )
        remaining_discount = (
            BNPC_WEEKLY_DISCOUNT_LIMIT - usage.discount_amount
        )

    discounted_lines = []
    eligible_spend_used = Decimal('0.00')
    discount_used = Decimal('0.00')
    for line in lines:
        gross_total = Decimal(line['line_total']).quantize(CENT)
        discount_type = line['discount_type']
        discount_amount = Decimal('0.00')
        if beneficiary_key and discount_type == Product.DISCOUNT_BNPC_5:
            eligible_spend = min(
                gross_total,
                remaining_spend,
                (remaining_discount / BNPC_RATE).quantize(CENT, rounding=ROUND_DOWN),
            )
            eligible_spend = max(eligible_spend, Decimal('0.00'))
            discount_amount = min(
                (eligible_spend * BNPC_RATE).quantize(CENT, rounding=ROUND_HALF_UP),
                remaining_discount,
            )
            remaining_spend -= eligible_spend
            remaining_discount -= discount_amount
            eligible_spend_used += eligible_spend
            discount_used += discount_amount
        elif (
            beneficiary_key
            and discount_type == Product.DISCOUNT_STATUTORY_20
        ):
            discount_amount = (gross_total * STATUTORY_RATE).quantize(
                CENT,
                rounding=ROUND_HALF_UP,
            )

        discounted_lines.append({
            **line,
            'gross_line_total': gross_total,
            'discount_amount': discount_amount,
            'line_total': gross_total - discount_amount,
        })

    if usage is not None:
        usage.eligible_spend += eligible_spend_used
        usage.discount_amount += discount_used
    return (
        discounted_lines,
        usage,
        sum((line['gross_line_total'] for line in discounted_lines), Decimal('0.00')),
        sum((line['line_total'] for line in discounted_lines), Decimal('0.00')),
    )


@transaction.atomic
def record_sale(
    *,
    business: Business,
    branch: Branch,
    cashier: User,
    request_id: UUID,
    request_fingerprint: str,
    lines: list[CheckoutQuoteLine],
    payments: list[dict],
    beneficiary_type: str,
    beneficiary_key: str,
    beneficiary_last4: str,
    is_offline: bool,
    sold_at=None,
) -> Sale:
    sold_at = sold_at or timezone.now()
    discounted_lines, usage, _, total = _discounted_lines(
        lines,
        business=business,
        beneficiary_key=beneficiary_key,
        sold_at=sold_at,
        is_offline=is_offline,
    )
    cash_received, change_due = validate_sale_payments(payments, total=total)

    sale = Sale.objects.create(
        business=business,
        branch=branch,
        cashier=cashier,
        request_id=request_id,
        request_fingerprint=request_fingerprint,
        sold_at=sold_at,
        total=total,
        cash_received=cash_received,
        change_due=change_due,
        is_offline=is_offline,
        discount_beneficiary_type=beneficiary_type,
        discount_beneficiary_key=beneficiary_key,
        discount_beneficiary_last4=beneficiary_last4,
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
                gross_line_total=line['gross_line_total'],
                discount_type=line['discount_type'],
                discount_amount=line['discount_amount'],
                line_total=line['line_total'],
            )
            for line_number, line in enumerate(discounted_lines, start=1)
        ]
    )
    SalePayment.objects.bulk_create(
        [
            SalePayment(
                business=business,
                sale=sale,
                method=payment['method'],
                amount=Decimal(payment['amount']).quantize(CENT),
                reference=payment.get('reference', '').strip(),
            )
            for payment in payments
        ]
    )
    sale.oversold = deduct_sale_stock(sale, allow_negative=is_offline)
    if sale.oversold:
        sale.save(update_fields=['oversold', 'updated_at'])
    if usage is not None:
        usage.save(update_fields=['eligible_spend', 'discount_amount', 'updated_at'])
    return sale


def sale_payments_for_replay(sale: Sale) -> list[dict]:
    return [
        {
            'method': payment.method,
            'amount': payment.amount,
            'reference': payment.reference,
        }
        for payment in sale.payments.order_by('method')
    ]
