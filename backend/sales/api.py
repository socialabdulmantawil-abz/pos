from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError
from django.http import HttpRequest
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import Field

from accounts.models import User, UserBranch
from catalog.pricing import (
    PriceNotFoundError,
    ProductUnitNotFoundError,
    aggregate_checkout_quantities,
    quote_checkout_items,
)
from core.permissions import require_roles
from core.security import require_csrf_token
from inventory.services import (
    InsufficientStockError,
    InventoryRuleViolation,
)
from organizations.models import Branch

from .models import Sale
from .services import record_cash_sale


router = Router()
SALE_ROLES = (User.ROLE_OWNER, User.ROLE_MANAGER, User.ROLE_CASHIER)


class CashSaleItemInput(Schema):
    product_unit_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)


class CashSaleInput(Schema):
    branch_id: UUID
    items: list[CashSaleItemInput] = Field(min_length=1, max_length=100)
    cash_received: Decimal = Field(gt=0, max_digits=20, decimal_places=2)
    request_id: UUID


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
    line_total: Decimal


class SaleOutput(Schema):
    id: UUID
    branch_id: UUID
    cashier_id: UUID
    request_id: UUID
    sold_at: datetime
    total: Decimal
    cash_received: Decimal
    change_due: Decimal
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


def _check_sale_replay(
    sale: Sale,
    *,
    branch_id: UUID,
    cash_received: Decimal,
    quantities: dict[UUID, Decimal],
) -> None:
    saved_quantities = dict(
        sale.items.values_list('product_unit_id', 'quantity')
    )
    if (
        sale.branch_id != branch_id
        or sale.cash_received != cash_received
        or saved_quantities != quantities
    ):
        raise HttpError(409, 'Request ID was already used for a different sale')


def _sale_output(sale: Sale) -> dict:
    return {
        'id': sale.id,
        'branch_id': sale.branch_id,
        'cashier_id': sale.cashier_id,
        'request_id': sale.request_id,
        'sold_at': sale.sold_at,
        'total': sale.total,
        'cash_received': sale.cash_received,
        'change_due': sale.change_due,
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
                'line_total': line.line_total,
            }
            for line in sale.items.order_by('line_number')
        ],
    }


@router.post('/', response=SaleOutput, auth=django_auth)
def create_cash_sale(request: HttpRequest, payload: CashSaleInput):
    require_csrf_token(request)
    require_roles(request.user, *SALE_ROLES)
    branch = _branch_for_sale(request, payload.branch_id)
    quantities = aggregate_checkout_quantities(
        (item.product_unit_id, item.quantity)
        for item in payload.items
    )

    existing = Sale.objects.filter(
        business_id=request.user.business_id,
        request_id=payload.request_id,
    ).first()
    if existing is not None:
        _check_sale_replay(
            existing,
            branch_id=branch.id,
            cash_received=payload.cash_received,
            quantities=quantities,
        )
        return _sale_output(existing)

    try:
        lines, total = quote_checkout_items(
            request.user.business_id,
            branch.id,
            quantities.items(),
        )
    except ProductUnitNotFoundError as exc:
        raise HttpError(404, 'Product unit not found') from exc
    except PriceNotFoundError as exc:
        raise HttpError(400, str(exc)) from exc

    if payload.cash_received < total:
        raise HttpError(400, 'Cash received must cover the sale total')

    try:
        sale = record_cash_sale(
            business=request.user.business,
            branch=branch,
            cashier=request.user,
            request_id=payload.request_id,
            lines=lines,
            total=total,
            cash_received=payload.cash_received,
        )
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
            branch_id=branch.id,
            cash_received=payload.cash_received,
            quantities=quantities,
        )
        return _sale_output(existing)
    return _sale_output(sale)


@router.get('/{sale_id}', response=SaleOutput, auth=django_auth)
def get_sale(request: HttpRequest, sale_id: UUID):
    require_roles(request.user, *SALE_ROLES)
    try:
        sale = Sale.objects.prefetch_related('items').get(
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
    return _sale_output(sale)
