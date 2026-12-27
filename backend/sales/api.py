from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from django.core import signing
from django.db import IntegrityError
from django.http import HttpRequest
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import Field

from accounts.models import User, UserBranch
from catalog.pricing import (
    OFFLINE_CATALOG_SALT,
    PriceNotFoundError,
    ProductUnitNotFoundError,
    aggregate_checkout_quantities,
    quote_checkout_items,
    quote_checkout_items_from_catalog,
)
from core.permissions import require_roles
from core.security import require_csrf_token
from inventory.services import (
    InsufficientStockError,
    InventoryRuleViolation,
)
from organizations.models import Branch

from .discounts import discount_beneficiary_identity
from .models import Sale, SalePayment
from .services import (
    SaleRuleViolation,
    record_sale,
    sale_payments_for_replay,
    sale_request_fingerprint,
)


router = Router()
SALE_ROLES = (User.ROLE_OWNER, User.ROLE_MANAGER, User.ROLE_CASHIER)


class SaleItemInput(Schema):
    product_unit_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)


class SalePaymentInput(Schema):
    method: Literal['cash', 'e_wallet', 'gcash', 'maya', 'card']
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=2)
    reference: str = Field(default='', max_length=100)


class SaleInput(Schema):
    branch_id: UUID
    items: list[SaleItemInput] = Field(min_length=1, max_length=100)
    payments: list[SalePaymentInput] | None = Field(
        default=None,
        min_length=1,
        max_length=2,
    )
    cash_received: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=20,
        decimal_places=2,
    )
    discount_beneficiary_type: Literal['senior', 'pwd'] | None = None
    discount_beneficiary_id: str | None = Field(
        default=None,
        min_length=4,
        max_length=64,
    )
    request_id: UUID


class OfflineSaleInput(SaleInput):
    sold_at: datetime
    catalog_token: str = Field(min_length=1, max_length=100000)


class SaleLineOutput(Schema):
    line_number: int
    product_unit_id: UUID
    sku: str
    product_name: str
    unit_name: str
    base_unit: str
    unit_factor: Decimal
    quantity: Decimal
    price_tier: str
    unit_price: Decimal
    discount_type: str
    gross_line_total: Decimal
    discount_amount: Decimal
    line_total: Decimal


class SalePaymentOutput(Schema):
    method: str
    amount: Decimal
    reference: str


class SaleOutput(Schema):
    id: UUID
    branch_id: UUID
    cashier_id: UUID
    request_id: UUID
    receipt_number: str
    sold_at: datetime
    subtotal: Decimal
    discount_total: Decimal
    total: Decimal
    cash_received: Decimal
    change_due: Decimal
    discount_beneficiary_type: str
    discount_beneficiary_last4: str
    is_offline: bool
    oversold: bool
    payments: list[SalePaymentOutput]
    items: list[SaleLineOutput]


class ReceiptOutput(Schema):
    receipt_number: str
    document_notice: str
    business_name: str
    branch_name: str
    cashier_name: str
    sold_at: datetime
    subtotal: Decimal
    discount_total: Decimal
    discount_beneficiary_type: str
    discount_beneficiary_last4: str
    total: Decimal
    payments: list[SalePaymentOutput]
    change_due: Decimal
    is_offline: bool
    oversold: bool
    items: list[SaleLineOutput]


def _branch_for_sale(request: HttpRequest, branch_id: UUID) -> Branch:
    try:
        branch = Branch.objects.get(
            id=branch_id,
            business_id=request.user.business_id,
            is_active=True,
        )
    except Branch.DoesNotExist as exc:
        raise HttpError(404, 'Branch not found') from exc

    if request.user.role != User.ROLE_OWNER and not UserBranch.objects.filter(
        business_id=request.user.business_id,
        user=request.user,
        branch=branch,
    ).exists():
        raise HttpError(403, 'You are not assigned to this branch')
    return branch


def _payments_for_payload(payload: SaleInput) -> list[dict]:
    if payload.payments is not None:
        if payload.cash_received is not None:
            raise HttpError(400, 'Send payments or cash_received, not both')
        return [
            {
                'method': payment.method,
                'amount': payment.amount,
                'reference': payment.reference.strip(),
            }
            for payment in payload.payments
        ]
    if payload.cash_received is None:
        raise HttpError(400, 'Payment details are required')
    return [{
        'method': SalePayment.CASH,
        'amount': payload.cash_received,
        'reference': '',
    }]


def _beneficiary_for_payload(payload: SaleInput) -> tuple[str, str, str]:
    identifier = payload.discount_beneficiary_id
    beneficiary_type = payload.discount_beneficiary_type
    if bool(identifier) != bool(beneficiary_type):
        raise HttpError(
            400,
            'Provide both discount_beneficiary_type and discount_beneficiary_id',
        )
    if not identifier:
        return '', '', ''
    try:
        key, last4 = discount_beneficiary_identity(identifier)
    except ValueError as exc:
        raise HttpError(400, str(exc)) from exc
    return beneficiary_type or '', key, last4


def _sale_fingerprint(
    payload: SaleInput,
    *,
    payments: list[dict],
    beneficiary_type: str,
    beneficiary_key: str,
    is_offline: bool,
    catalog_token: str = '',
    sold_at=None,
) -> tuple[dict[UUID, Decimal], str]:
    quantities = aggregate_checkout_quantities(
        (item.product_unit_id, item.quantity)
        for item in payload.items
    )
    fingerprint = sale_request_fingerprint(
        branch_id=payload.branch_id,
        quantities=quantities,
        payments=payments,
        beneficiary_type=beneficiary_type,
        beneficiary_key=beneficiary_key,
        is_offline=is_offline,
        sold_at=sold_at,
        catalog_token=catalog_token,
    )
    return quantities, fingerprint


def _check_sale_replay(
    sale: Sale,
    *,
    fingerprint: str,
    branch_id: UUID,
    quantities: dict[UUID, Decimal],
    payments: list[dict],
    beneficiary_key: str,
    is_offline: bool,
) -> None:
    if sale.request_fingerprint:
        if sale.request_fingerprint != fingerprint:
            raise HttpError(409, 'Request ID was already used for a different sale')
        return

    saved_quantities = dict(
        sale.items.values_list('product_unit_id', 'quantity')
    )
    normalized_payments = sorted(
        (
            payment['method'],
            Decimal(payment['amount']).quantize(Decimal('0.01')),
            payment.get('reference', '').strip(),
        )
        for payment in payments
    )
    saved_payments = sorted(
        (
            payment['method'],
            payment['amount'],
            payment['reference'],
        )
        for payment in sale_payments_for_replay(sale)
    )
    if (
        sale.branch_id != branch_id
        or saved_quantities != quantities
        or normalized_payments != saved_payments
        or sale.discount_beneficiary_key != beneficiary_key
        or sale.is_offline != is_offline
    ):
        raise HttpError(409, 'Request ID was already used for a different sale')


def _sale_output(sale: Sale) -> dict:
    items = list(sale.items.order_by('line_number'))
    subtotal = sum(
        (line.gross_line_total for line in items),
        Decimal('0.00'),
    )
    discount_total = sum(
        (line.discount_amount for line in items),
        Decimal('0.00'),
    )
    return {
        'id': sale.id,
        'branch_id': sale.branch_id,
        'cashier_id': sale.cashier_id,
        'request_id': sale.request_id,
        'receipt_number': str(sale.request_id),
        'sold_at': sale.sold_at,
        'subtotal': subtotal,
        'discount_total': discount_total,
        'total': sale.total,
        'cash_received': sale.cash_received,
        'change_due': sale.change_due,
        'discount_beneficiary_type': sale.discount_beneficiary_type,
        'discount_beneficiary_last4': sale.discount_beneficiary_last4,
        'is_offline': sale.is_offline,
        'oversold': sale.oversold,
        'payments': [
            {
                'method': payment.method,
                'amount': payment.amount,
                'reference': payment.reference,
            }
            for payment in sale.payments.order_by('method')
        ],
        'items': [
            {
                'line_number': line.line_number,
                'product_unit_id': line.product_unit_id,
                'sku': line.sku,
                'product_name': line.product_name,
                'unit_name': line.unit_name,
                'base_unit': line.base_unit,
                'unit_factor': line.unit_factor,
                'quantity': line.quantity,
                'price_tier': line.price_tier,
                'unit_price': line.unit_price,
                'discount_type': line.discount_type,
                'gross_line_total': line.gross_line_total,
                'discount_amount': line.discount_amount,
                'line_total': line.line_total,
            }
            for line in items
        ],
    }


def _record_sale_from_payload(
    request: HttpRequest,
    payload: SaleInput,
    *,
    lines: list,
    payments: list[dict],
    is_offline: bool,
    sold_at=None,
    catalog_token: str = '',
):
    branch = _branch_for_sale(request, payload.branch_id)
    beneficiary_type, beneficiary_key, beneficiary_last4 = (
        _beneficiary_for_payload(payload)
    )
    quantities, fingerprint = _sale_fingerprint(
        payload,
        payments=payments,
        beneficiary_type=beneficiary_type,
        beneficiary_key=beneficiary_key,
        is_offline=is_offline,
        catalog_token=catalog_token,
        sold_at=sold_at,
    )

    existing = Sale.objects.filter(
        business_id=request.user.business_id,
        request_id=payload.request_id,
    ).first()
    if existing is not None:
        _check_sale_replay(
            existing,
            fingerprint=fingerprint,
            branch_id=branch.id,
            quantities=quantities,
            payments=payments,
            beneficiary_key=beneficiary_key,
            is_offline=is_offline,
        )
        return _sale_output(existing)

    try:
        sale = record_sale(
            business=request.user.business,
            branch=branch,
            cashier=request.user,
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            lines=lines,
            payments=payments,
            beneficiary_type=beneficiary_type,
            beneficiary_key=beneficiary_key,
            beneficiary_last4=beneficiary_last4,
            is_offline=is_offline,
            sold_at=sold_at,
        )
    except SaleRuleViolation as exc:
        raise HttpError(409 if is_offline else 400, str(exc)) from exc
    except (InsufficientStockError, InventoryRuleViolation) as exc:
        raise HttpError(409, str(exc)) from exc
    except IntegrityError:
        existing = Sale.objects.filter(
            business_id=request.user.business_id,
            request_id=payload.request_id,
        ).first()
        if existing is None:
            raise
        _check_sale_replay(
            existing,
            fingerprint=fingerprint,
            branch_id=branch.id,
            quantities=quantities,
            payments=payments,
            beneficiary_key=beneficiary_key,
            is_offline=is_offline,
        )
        sale = existing
    return _sale_output(sale)


@router.post('/', response=SaleOutput, auth=django_auth)
def create_sale(request: HttpRequest, payload: SaleInput):
    require_csrf_token(request)
    require_roles(request.user, *SALE_ROLES)
    branch = _branch_for_sale(request, payload.branch_id)
    payments = _payments_for_payload(payload)
    beneficiary_type, beneficiary_key, _ = _beneficiary_for_payload(payload)
    quantities, fingerprint = _sale_fingerprint(
        payload,
        payments=payments,
        beneficiary_type=beneficiary_type,
        beneficiary_key=beneficiary_key,
        is_offline=False,
    )
    existing = Sale.objects.filter(
        business_id=request.user.business_id,
        request_id=payload.request_id,
    ).first()
    if existing is not None:
        _check_sale_replay(
            existing,
            fingerprint=fingerprint,
            branch_id=branch.id,
            quantities=quantities,
            payments=payments,
            beneficiary_key=beneficiary_key,
            is_offline=False,
        )
        return _sale_output(existing)

    try:
        lines, _ = quote_checkout_items(
            request.user.business_id,
            branch.id,
            quantities.items(),
        )
    except ProductUnitNotFoundError as exc:
        raise HttpError(404, 'Product unit not found') from exc
    except PriceNotFoundError as exc:
        raise HttpError(400, str(exc)) from exc

    return _record_sale_from_payload(
        request,
        payload,
        lines=lines,
        payments=payments,
        is_offline=False,
    )


@router.get('', response=list[SaleOutput], auth=django_auth)
def list_sales(request: HttpRequest):
    require_roles(request.user, *SALE_ROLES)
    sales = Sale.objects.filter(
        business_id=request.user.business_id,
    ).select_related(
        'business',
        'branch',
        'cashier',
    ).prefetch_related(
        'items',
        'payments',
    )

    if request.user.role != User.ROLE_OWNER:
        assigned_branch_ids = UserBranch.objects.filter(
            business_id=request.user.business_id,
            user=request.user,
        ).values_list('branch_id', flat=True)
        sales = sales.filter(branch_id__in=assigned_branch_ids)

    return [_sale_output(sale) for sale in sales.order_by('-sold_at')[:100]]


@router.post('/sync', response=SaleOutput, auth=django_auth)
def sync_offline_sale(request: HttpRequest, payload: OfflineSaleInput):
    require_csrf_token(request)
    require_roles(request.user, *SALE_ROLES)
    branch = _branch_for_sale(request, payload.branch_id)
    if timezone.is_naive(payload.sold_at):
        raise HttpError(400, 'Offline sold_at must include a timezone')
    if payload.sold_at > timezone.now():
        raise HttpError(400, 'Offline sold_at cannot be in the future')
    try:
        catalog = signing.loads(
            payload.catalog_token,
            salt=OFFLINE_CATALOG_SALT,
        )
    except signing.BadSignature as exc:
        raise HttpError(400, 'Offline catalog signature is invalid') from exc
    if (
        catalog.get('business_id') != str(request.user.business_id)
        or catalog.get('branch_id') != str(branch.id)
    ):
        raise HttpError(403, 'Offline catalog does not belong to this branch')
    try:
        issued_at = datetime.fromisoformat(catalog['issued_at'])
    except (KeyError, TypeError, ValueError) as exc:
        raise HttpError(400, 'Offline catalog timestamp is invalid') from exc
    if timezone.is_naive(issued_at) or payload.sold_at < issued_at:
        raise HttpError(400, 'Offline sale predates its signed catalog')

    payments = _payments_for_payload(payload)
    quantities = aggregate_checkout_quantities(
        (item.product_unit_id, item.quantity)
        for item in payload.items
    )
    try:
        lines, _ = quote_checkout_items_from_catalog(
            catalog,
            branch.id,
            quantities.items(),
        )
    except ProductUnitNotFoundError as exc:
        raise HttpError(404, 'Product unit not found in offline catalog') from exc
    except PriceNotFoundError as exc:
        raise HttpError(400, str(exc)) from exc

    return _record_sale_from_payload(
        request,
        payload,
        lines=lines,
        payments=payments,
        is_offline=True,
        sold_at=payload.sold_at,
        catalog_token=payload.catalog_token,
    )


def _sale_for_user(request: HttpRequest, sale_id: UUID) -> Sale:
    require_roles(request.user, *SALE_ROLES)
    try:
        sale = Sale.objects.select_related(
            'business',
            'branch',
            'cashier',
        ).prefetch_related(
            'items',
            'payments',
        ).get(
            id=sale_id,
            business_id=request.user.business_id,
        )
    except Sale.DoesNotExist as exc:
        raise HttpError(404, 'Sale not found') from exc
    if request.user.role != User.ROLE_OWNER and not UserBranch.objects.filter(
        business_id=request.user.business_id,
        user=request.user,
        branch_id=sale.branch_id,
    ).exists():
        raise HttpError(403, 'You are not assigned to this branch')
    return sale


@router.get('/{sale_id}/receipt', response=ReceiptOutput, auth=django_auth)
def get_sale_receipt(request: HttpRequest, sale_id: UUID):
    sale = _sale_for_user(request, sale_id)
    output = _sale_output(sale)
    return {
        'receipt_number': output['receipt_number'],
        'document_notice': 'INTERNAL SALE RECEIPT - NOT A BIR TAX INVOICE',
        'business_name': sale.business.name,
        'branch_name': sale.branch.name,
        'cashier_name': sale.cashier.full_name,
        'sold_at': sale.sold_at,
        'subtotal': output['subtotal'],
        'discount_total': output['discount_total'],
        'discount_beneficiary_type': sale.discount_beneficiary_type,
        'discount_beneficiary_last4': sale.discount_beneficiary_last4,
        'total': sale.total,
        'payments': output['payments'],
        'change_due': sale.change_due,
        'is_offline': sale.is_offline,
        'oversold': sale.oversold,
        'items': output['items'],
    }


@router.get('/{sale_id}', response=SaleOutput, auth=django_auth)
def get_sale(request: HttpRequest, sale_id: UUID):
    return _sale_output(_sale_for_user(request, sale_id))
