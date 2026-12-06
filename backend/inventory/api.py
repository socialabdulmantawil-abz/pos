from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from django.db import IntegrityError
from django.http import HttpRequest
from ninja import Query, Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import Field

from accounts.models import User, UserBranch
from catalog.models import Product
from core.permissions import require_roles
from core.security import require_csrf_token
from organizations.models import Branch

from .models import InventoryBalance, InventoryMovement
from .services import (
    InsufficientStockError,
    InventoryRequestConflict,
    InventoryRuleViolation,
    record_manual_movement,
)


router = Router()
INVENTORY_MANAGERS = (User.ROLE_OWNER, User.ROLE_MANAGER)
INVENTORY_VIEWERS = (
    User.ROLE_OWNER,
    User.ROLE_MANAGER,
    User.ROLE_CASHIER,
    User.ROLE_STOCK_CLERK,
)


class InventoryBalanceOutput(Schema):
    branch_id: UUID
    product_id: UUID
    sku: str
    product_name: str
    base_unit: str
    on_hand: Decimal


class InventoryMovementInput(Schema):
    branch_id: UUID
    product_id: UUID
    movement_type: Literal['opening', 'adjustment']
    quantity_delta: Decimal = Field(max_digits=18, decimal_places=6)
    reason: str = Field(min_length=1, max_length=200)
    request_id: UUID


class InventoryMovementOutput(Schema):
    id: UUID
    branch_id: UUID
    product_id: UUID
    movement_type: str
    quantity_delta: Decimal
    balance_after: Decimal
    base_unit: str
    reason: str
    request_id: UUID | None
    sale_line_id: UUID | None
    created_by_id: UUID
    created_at: datetime


def _branch_for_user(request: HttpRequest, branch_id: UUID) -> Branch:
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


def _movement_output(movement: InventoryMovement) -> dict:
    return {
        'id': movement.id,
        'branch_id': movement.branch_id,
        'product_id': movement.product_id,
        'movement_type': movement.movement_type,
        'quantity_delta': movement.quantity_delta,
        'balance_after': movement.balance_after,
        'base_unit': movement.base_unit,
        'reason': movement.reason,
        'request_id': movement.request_id,
        'sale_line_id': movement.sale_line_id,
        'created_by_id': movement.created_by_id,
        'created_at': movement.created_at,
    }


@router.get('/balances', response=list[InventoryBalanceOutput], auth=django_auth)
def list_inventory_balances(request: HttpRequest, branch_id: UUID):
    require_roles(request.user, *INVENTORY_VIEWERS)
    branch = _branch_for_user(request, branch_id)
    products = list(
        Product.objects.filter(
            business_id=request.user.business_id,
            is_active=True,
        ).order_by('sku', 'id')
    )
    balances = {
        balance.product_id: balance
        for balance in InventoryBalance.objects.filter(
            business_id=request.user.business_id,
            branch=branch,
            product_id__in=[product.id for product in products],
        )
    }
    return [
        {
            'branch_id': branch.id,
            'product_id': product.id,
            'sku': product.sku,
            'product_name': product.name,
            'base_unit': product.base_unit,
            'on_hand': (
                balances[product.id].on_hand
                if product.id in balances
                else Decimal('0.000000')
            ),
        }
        for product in products
    ]


@router.get('/movements', response=list[InventoryMovementOutput], auth=django_auth)
def list_inventory_movements(
    request: HttpRequest,
    branch_id: UUID,
    product_id: UUID | None = None,
    limit: int = Query(100, ge=1, le=500),
):
    require_roles(request.user, *INVENTORY_VIEWERS)
    branch = _branch_for_user(request, branch_id)
    movements = InventoryMovement.objects.filter(
        business_id=request.user.business_id,
        branch=branch,
    ).order_by('-created_at', '-id')
    if product_id is not None:
        movements = movements.filter(product_id=product_id)
    return [
        _movement_output(movement)
        for movement in movements[:limit]
    ]


@router.post('/movements', response=InventoryMovementOutput, auth=django_auth)
def create_inventory_movement(
    request: HttpRequest,
    payload: InventoryMovementInput,
):
    require_csrf_token(request)
    require_roles(request.user, *INVENTORY_MANAGERS)
    branch = _branch_for_user(request, payload.branch_id)
    reason = payload.reason.strip()
    if not reason:
        raise HttpError(400, 'A reason is required')
    if (
        payload.quantity_delta == 0
        and payload.movement_type != InventoryMovement.OPENING
    ):
        raise HttpError(400, 'Inventory movement quantity cannot be zero')
    if (
        payload.movement_type == InventoryMovement.OPENING
        and payload.quantity_delta < 0
    ):
        raise HttpError(400, 'Opening stock quantity must be positive')

    existing = InventoryMovement.objects.filter(
        business_id=request.user.business_id,
        request_id=payload.request_id,
    ).first()
    if existing is not None:
        if (
            existing.branch_id != branch.id
            or existing.product_id != payload.product_id
            or existing.movement_type != payload.movement_type
            or existing.quantity_delta != payload.quantity_delta
            or existing.reason != reason
        ):
            raise HttpError(
                409,
                'Request ID was already used for a different inventory movement',
            )
        return _movement_output(existing)

    try:
        product = Product.objects.get(
            id=payload.product_id,
            business_id=request.user.business_id,
            is_active=True,
        )
    except Product.DoesNotExist as exc:
        raise HttpError(404, 'Product not found') from exc

    try:
        movement = record_manual_movement(
            business=request.user.business,
            branch=branch,
            product_id=product.id,
            created_by=request.user,
            movement_type=payload.movement_type,
            quantity_delta=payload.quantity_delta,
            reason=reason,
            request_id=payload.request_id,
        )
    except (InventoryRequestConflict, InventoryRuleViolation) as exc:
        raise HttpError(409, str(exc)) from exc
    except InsufficientStockError as exc:
        raise HttpError(409, str(exc)) from exc
    except IntegrityError:
        existing = InventoryMovement.objects.filter(
            business_id=request.user.business_id,
            request_id=payload.request_id,
        ).first()
        if existing is None:
            raise
        if (
            existing.branch_id != branch.id
            or existing.product_id != product.id
            or existing.movement_type != payload.movement_type
            or existing.quantity_delta != payload.quantity_delta
            or existing.reason != reason
        ):
            raise HttpError(
                409,
                'Request ID was already used for a different inventory movement',
            )
        movement = existing
    return _movement_output(movement)
