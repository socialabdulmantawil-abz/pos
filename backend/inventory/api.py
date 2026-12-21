import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from django.db import IntegrityError
from django.db.models import Prefetch, Q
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

from .models import (
    InventoryBalance,
    InventoryMovement,
    StockCount,
    StockCountLine,
    StockReceipt,
    StockTransfer,
    StockTransferLine,
)
from .services import (
    InsufficientStockError,
    InventoryRequestConflict,
    InventoryRuleViolation,
    StockCountItemData,
    StockReceiptItemData,
    StockTransferItemData,
    create_stock_count_draft,
    post_stock_count as post_stock_count_service,
    record_manual_movement,
    record_stock_receipt,
    record_stock_transfer,
    update_stock_count_lines,
)


router = Router()
INVENTORY_MANAGERS = (User.ROLE_OWNER, User.ROLE_MANAGER)
INVENTORY_VIEWERS = (
    User.ROLE_OWNER,
    User.ROLE_MANAGER,
    User.ROLE_CASHIER,
    User.ROLE_STOCK_CLERK,
)
STOCK_COUNT_RECORDERS = (
    User.ROLE_OWNER,
    User.ROLE_MANAGER,
    User.ROLE_STOCK_CLERK,
)
STOCK_TRANSFER_RECORDERS = (
    User.ROLE_OWNER,
    User.ROLE_MANAGER,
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


class StockReceiptItemInput(Schema):
    product_unit_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    unit_cost: Decimal = Field(
        ge=0,
        max_digits=12,
        decimal_places=4,
        description='Cost per selected product unit, in the business currency.',
    )
    expiration_date: date | None = Field(
        default=None,
        description='Original expiration date printed by the manufacturer.',
    )


class StockReceiptInput(Schema):
    branch_id: UUID
    supplier_name: str = Field(default='', max_length=200)
    supplier_reference: str = Field(default='', max_length=100)
    items: list[StockReceiptItemInput] = Field(min_length=1, max_length=100)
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
    transfer_line_id: UUID | None
    created_by_id: UUID
    created_at: datetime


class StockReceiptItemOutput(Schema):
    line_number: int
    product_id: UUID
    product_unit_id: UUID
    sku: str
    product_name: str
    unit_name: str
    base_unit: str
    unit_factor: Decimal
    quantity: Decimal
    quantity_base: Decimal
    unit_cost: Decimal
    base_unit_cost: Decimal
    line_total: Decimal
    expiration_date: date | None


class StockReceiptOutput(Schema):
    id: UUID
    branch_id: UUID
    supplier_name: str
    supplier_reference: str
    request_id: UUID
    created_by_id: UUID
    created_at: datetime
    items: list[StockReceiptItemOutput]


class StockCountCreateInput(Schema):
    branch_id: UUID
    note: str = Field(default='', max_length=200)
    request_id: UUID


class StockCountItemInput(Schema):
    product_id: UUID
    counted_quantity: Decimal = Field(
        ge=0,
        max_digits=18,
        decimal_places=6,
    )


class StockCountUpdateInput(Schema):
    items: list[StockCountItemInput] = Field(min_length=1, max_length=500)


class StockCountItemOutput(Schema):
    line_number: int
    product_id: UUID
    sku: str
    product_name: str
    base_unit: str
    counted_quantity: Decimal | None
    system_quantity: Decimal | None
    variance: Decimal | None
    movement_id: UUID | None


class StockCountOutput(Schema):
    id: UUID
    branch_id: UUID
    status: str
    note: str
    request_id: UUID
    created_by_id: UUID
    posted_by_id: UUID | None
    posted_at: datetime | None
    created_at: datetime
    items: list[StockCountItemOutput]


class StockTransferItemInput(Schema):
    product_id: UUID
    quantity_base: Decimal = Field(
        gt=0,
        max_digits=18,
        decimal_places=6,
    )
    expiration_date: date | None = Field(
        default=None,
        description='Original expiration date printed by the manufacturer.',
    )


class StockTransferInput(Schema):
    source_branch_id: UUID
    destination_branch_id: UUID
    items: list[StockTransferItemInput] = Field(min_length=1, max_length=100)
    request_id: UUID


class StockTransferItemOutput(Schema):
    line_number: int
    product_id: UUID
    sku: str
    product_name: str
    base_unit: str
    quantity_base: Decimal
    expiration_date: date | None
    source_movement_id: UUID
    destination_movement_id: UUID


class StockTransferOutput(Schema):
    id: UUID
    source_branch_id: UUID
    destination_branch_id: UUID
    request_id: UUID
    created_by_id: UUID
    created_at: datetime
    items: list[StockTransferItemOutput]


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
        'transfer_line_id': movement.transfer_line_id,
        'created_by_id': movement.created_by_id,
        'created_at': movement.created_at,
    }


def _receipt_fingerprint(
    *,
    branch_id: UUID,
    supplier_name: str,
    supplier_reference: str,
    items: list[StockReceiptItemInput],
) -> str:
    payload = {
        'branch_id': str(branch_id),
        'supplier_name': supplier_name,
        'supplier_reference': supplier_reference,
        'items': [
            {
                'product_unit_id': str(item.product_unit_id),
                'quantity': format(item.quantity.normalize(), 'f'),
                'unit_cost': format(item.unit_cost.normalize(), 'f'),
                'expiration_date': (
                    item.expiration_date.isoformat()
                    if item.expiration_date is not None
                    else None
                ),
            }
            for item in items
        ],
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    ).hexdigest()


def _receipt_output(receipt: StockReceipt) -> dict:
    return {
        'id': receipt.id,
        'branch_id': receipt.branch_id,
        'supplier_name': receipt.supplier_name,
        'supplier_reference': receipt.supplier_reference,
        'request_id': receipt.request_id,
        'created_by_id': receipt.created_by_id,
        'created_at': receipt.created_at,
        'items': [
            {
                'line_number': line.line_number,
                'product_id': line.product_id,
                'product_unit_id': line.product_unit_id,
                'sku': line.sku,
                'product_name': line.product_name,
                'unit_name': line.unit_name,
                'base_unit': line.base_unit,
                'unit_factor': line.unit_factor,
                'quantity': line.quantity,
                'quantity_base': line.quantity_base,
                'unit_cost': line.received_unit_cost,
                'base_unit_cost': line.base_unit_cost,
                'line_total': line.line_total,
                'expiration_date': line.expiration_date,
            }
            for line in receipt.items.order_by('line_number')
        ],
    }


def _stock_receipt_for_user(request: HttpRequest, receipt_id: UUID) -> StockReceipt:
    require_roles(request.user, *INVENTORY_MANAGERS)
    try:
        receipt = StockReceipt.objects.prefetch_related('items').get(
            id=receipt_id,
            business_id=request.user.business_id,
        )
    except StockReceipt.DoesNotExist as exc:
        raise HttpError(404, 'Stock receipt not found') from exc
    _branch_for_user(request, receipt.branch_id)
    return receipt


def _stock_count_fingerprint(*, branch_id: UUID, note: str) -> str:
    payload = {
        'branch_id': str(branch_id),
        'note': note,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    ).hexdigest()


def _stock_count_items_prefetch() -> Prefetch:
    return Prefetch(
        'items',
        queryset=StockCountLine.objects.select_related(
            'inventory_movement'
        ).order_by('line_number'),
    )


def _stock_count_for_user(request: HttpRequest, count_id: UUID) -> StockCount:
    try:
        count = (
            StockCount.objects.filter(business_id=request.user.business_id)
            .prefetch_related(_stock_count_items_prefetch())
            .get(id=count_id)
        )
    except StockCount.DoesNotExist as exc:
        raise HttpError(404, 'Stock count not found') from exc
    _branch_for_user(request, count.branch_id)
    return count


def _stock_count_output(count: StockCount) -> dict:
    items = []
    for line in count.items.all():
        movement = getattr(line, 'inventory_movement', None)
        items.append({
            'line_number': line.line_number,
            'product_id': line.product_id,
            'sku': line.sku,
            'product_name': line.product_name,
            'base_unit': line.base_unit,
            'counted_quantity': line.counted_quantity,
            'system_quantity': line.system_quantity,
            'variance': line.variance,
            'movement_id': movement.id if movement is not None else None,
        })
    return {
        'id': count.id,
        'branch_id': count.branch_id,
        'status': count.status,
        'note': count.note,
        'request_id': count.request_id,
        'created_by_id': count.created_by_id,
        'posted_by_id': count.posted_by_id,
        'posted_at': count.posted_at,
        'created_at': count.created_at,
        'items': items,
    }


def _stock_transfer_fingerprint(
    *,
    source_branch_id: UUID,
    destination_branch_id: UUID,
    items: list[StockTransferItemInput],
) -> str:
    payload = {
        'source_branch_id': str(source_branch_id),
        'destination_branch_id': str(destination_branch_id),
        'items': [
            {
                'product_id': str(item.product_id),
                'quantity_base': format(item.quantity_base.normalize(), 'f'),
                'expiration_date': (
                    item.expiration_date.isoformat()
                    if item.expiration_date is not None
                    else None
                ),
            }
            for item in items
        ],
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    ).hexdigest()


def _stock_transfer_output(transfer: StockTransfer) -> dict:
    items = []
    for line in transfer.items.all():
        movements = sorted(
            line.inventory_movements.all(),
            key=lambda movement: movement.quantity_delta,
        )
        source_movement = movements[0]
        destination_movement = movements[-1]
        items.append({
            'line_number': line.line_number,
            'product_id': line.product_id,
            'sku': line.sku,
            'product_name': line.product_name,
            'base_unit': line.base_unit,
            'quantity_base': line.quantity_base,
            'expiration_date': line.expiration_date,
            'source_movement_id': source_movement.id,
            'destination_movement_id': destination_movement.id,
        })
    return {
        'id': transfer.id,
        'source_branch_id': transfer.source_branch_id,
        'destination_branch_id': transfer.destination_branch_id,
        'request_id': transfer.request_id,
        'created_by_id': transfer.created_by_id,
        'created_at': transfer.created_at,
        'items': items,
    }


def _stock_transfer_for_user(
    request: HttpRequest,
    transfer_id: UUID,
) -> StockTransfer:
    try:
        transfer = (
            StockTransfer.objects.filter(business_id=request.user.business_id)
            .prefetch_related(
                Prefetch(
                    'items',
                    queryset=StockTransferLine.objects.prefetch_related(
                        'inventory_movements'
                    ).order_by('line_number'),
                )
            )
            .get(id=transfer_id)
        )
    except StockTransfer.DoesNotExist as exc:
        raise HttpError(404, 'Stock transfer not found') from exc
    _branch_for_user(request, transfer.source_branch_id)
    _branch_for_user(request, transfer.destination_branch_id)
    return transfer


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


@router.post('/receipts', response=StockReceiptOutput, auth=django_auth)
def create_stock_receipt(request: HttpRequest, payload: StockReceiptInput):
    require_csrf_token(request)
    require_roles(request.user, *INVENTORY_MANAGERS)
    branch = _branch_for_user(request, payload.branch_id)
    supplier_name = payload.supplier_name.strip()
    supplier_reference = payload.supplier_reference.strip()
    fingerprint = _receipt_fingerprint(
        branch_id=branch.id,
        supplier_name=supplier_name,
        supplier_reference=supplier_reference,
        items=payload.items,
    )
    items: list[StockReceiptItemData] = [
        {
            'product_unit_id': item.product_unit_id,
            'quantity': item.quantity,
            'unit_cost': item.unit_cost,
            'expiration_date': item.expiration_date,
        }
        for item in payload.items
    ]

    try:
        receipt = record_stock_receipt(
            business=request.user.business,
            branch=branch,
            created_by=request.user,
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            supplier_name=supplier_name,
            supplier_reference=supplier_reference,
            items=items,
        )
    except InventoryRequestConflict as exc:
        raise HttpError(409, str(exc)) from exc
    except InventoryRuleViolation as exc:
        raise HttpError(409, str(exc)) from exc
    except IntegrityError:
        receipt = StockReceipt.objects.filter(
            business_id=request.user.business_id,
            request_id=payload.request_id,
        ).first()
        if receipt is None:
            raise
        if receipt.request_fingerprint != fingerprint:
            raise HttpError(
                409,
                'Request ID was already used for a different stock receipt',
            )
    return _receipt_output(receipt)


@router.get('/receipts', response=list[StockReceiptOutput], auth=django_auth)
def list_stock_receipts(
    request: HttpRequest,
    branch_id: UUID,
    limit: int = Query(100, ge=1, le=500),
):
    require_roles(request.user, *INVENTORY_MANAGERS)
    branch = _branch_for_user(request, branch_id)
    receipts = StockReceipt.objects.filter(
        business_id=request.user.business_id,
        branch=branch,
    ).prefetch_related('items').order_by('-created_at', '-id')
    return [_receipt_output(receipt) for receipt in receipts[:limit]]


@router.get(
    '/receipts/{receipt_id}',
    response=StockReceiptOutput,
    auth=django_auth,
)
def get_stock_receipt(request: HttpRequest, receipt_id: UUID):
    return _receipt_output(_stock_receipt_for_user(request, receipt_id))


@router.post('/transfers', response=StockTransferOutput, auth=django_auth)
def create_stock_transfer(request: HttpRequest, payload: StockTransferInput):
    require_csrf_token(request)
    require_roles(request.user, *STOCK_TRANSFER_RECORDERS)
    source_branch = _branch_for_user(request, payload.source_branch_id)
    destination_branch = _branch_for_user(request, payload.destination_branch_id)
    if source_branch.id == destination_branch.id:
        raise HttpError(409, 'Source and destination branches must be different')

    fingerprint = _stock_transfer_fingerprint(
        source_branch_id=source_branch.id,
        destination_branch_id=destination_branch.id,
        items=payload.items,
    )
    items: list[StockTransferItemData] = [
        {
            'product_id': item.product_id,
            'quantity_base': item.quantity_base,
            'expiration_date': item.expiration_date,
        }
        for item in payload.items
    ]

    try:
        transfer = record_stock_transfer(
            business=request.user.business,
            source_branch=source_branch,
            destination_branch=destination_branch,
            created_by=request.user,
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            items=items,
        )
    except InventoryRequestConflict as exc:
        raise HttpError(409, str(exc)) from exc
    except (InventoryRuleViolation, InsufficientStockError) as exc:
        raise HttpError(409, str(exc)) from exc
    except IntegrityError:
        transfer = StockTransfer.objects.filter(
            business_id=request.user.business_id,
            request_id=payload.request_id,
        ).first()
        if transfer is None:
            raise
        if transfer.request_fingerprint != fingerprint:
            raise HttpError(
                409,
                'Request ID was already used for a different stock transfer',
            )
    return _stock_transfer_output(
        _stock_transfer_for_user(request, transfer.id)
    )


@router.get('/transfers', response=list[StockTransferOutput], auth=django_auth)
def list_stock_transfers(
    request: HttpRequest,
    branch_id: UUID,
    limit: int = Query(100, ge=1, le=500),
):
    require_roles(request.user, *INVENTORY_VIEWERS)
    branch = _branch_for_user(request, branch_id)
    transfers = (
        StockTransfer.objects.filter(
            business_id=request.user.business_id,
        )
        .filter(Q(source_branch=branch) | Q(destination_branch=branch))
        .prefetch_related(
            Prefetch(
                'items',
                queryset=StockTransferLine.objects.prefetch_related(
                    'inventory_movements'
                ).order_by('line_number'),
            )
        )
        .order_by('-created_at', '-id')
    )
    return [_stock_transfer_output(transfer) for transfer in transfers[:limit]]


@router.get(
    '/transfers/{transfer_id}',
    response=StockTransferOutput,
    auth=django_auth,
)
def get_stock_transfer(request: HttpRequest, transfer_id: UUID):
    require_roles(request.user, *INVENTORY_VIEWERS)
    return _stock_transfer_output(
        _stock_transfer_for_user(request, transfer_id)
    )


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


@router.post('/counts', response=StockCountOutput, auth=django_auth)
def create_stock_count(request: HttpRequest, payload: StockCountCreateInput):
    require_csrf_token(request)
    require_roles(request.user, *STOCK_COUNT_RECORDERS)
    branch = _branch_for_user(request, payload.branch_id)
    note = payload.note.strip()
    fingerprint = _stock_count_fingerprint(branch_id=branch.id, note=note)
    try:
        count = create_stock_count_draft(
            business=request.user.business,
            branch=branch,
            created_by=request.user,
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            note=note,
        )
    except (InventoryRequestConflict, InventoryRuleViolation) as exc:
        raise HttpError(409, str(exc)) from exc
    except IntegrityError:
        count = StockCount.objects.filter(
            business_id=request.user.business_id,
            request_id=payload.request_id,
        ).first()
        if count is None:
            raise
        if count.request_fingerprint != fingerprint:
            raise HttpError(
                409,
                'Request ID was already used for a different stock count',
            )
    return _stock_count_output(_stock_count_for_user(request, count.id))


@router.get('/counts', response=list[StockCountOutput], auth=django_auth)
def list_stock_counts(
    request: HttpRequest,
    branch_id: UUID,
    limit: int = Query(100, ge=1, le=500),
):
    require_roles(request.user, *INVENTORY_VIEWERS)
    branch = _branch_for_user(request, branch_id)
    counts = (
        StockCount.objects.filter(
            business_id=request.user.business_id,
            branch=branch,
        )
        .prefetch_related(_stock_count_items_prefetch())
        .order_by('-created_at', '-id')
    )
    return [_stock_count_output(count) for count in counts[:limit]]


@router.get('/counts/{count_id}', response=StockCountOutput, auth=django_auth)
def get_stock_count(request: HttpRequest, count_id: UUID):
    require_roles(request.user, *INVENTORY_VIEWERS)
    return _stock_count_output(_stock_count_for_user(request, count_id))


@router.patch('/counts/{count_id}', response=StockCountOutput, auth=django_auth)
def update_stock_count(
    request: HttpRequest,
    count_id: UUID,
    payload: StockCountUpdateInput,
):
    require_csrf_token(request)
    require_roles(request.user, *STOCK_COUNT_RECORDERS)
    _stock_count_for_user(request, count_id)
    items: list[StockCountItemData] = [
        {
            'product_id': item.product_id,
            'counted_quantity': item.counted_quantity,
        }
        for item in payload.items
    ]
    try:
        update_stock_count_lines(
            business=request.user.business,
            count_id=count_id,
            items=items,
        )
    except StockCount.DoesNotExist as exc:
        raise HttpError(404, 'Stock count not found') from exc
    except InventoryRuleViolation as exc:
        raise HttpError(409, str(exc)) from exc
    return _stock_count_output(_stock_count_for_user(request, count_id))


@router.post('/counts/{count_id}/post', response=StockCountOutput, auth=django_auth)
def post_stock_count(request: HttpRequest, count_id: UUID):
    require_csrf_token(request)
    require_roles(request.user, *STOCK_COUNT_RECORDERS)
    _stock_count_for_user(request, count_id)
    try:
        post_stock_count_service(
            business=request.user.business,
            count_id=count_id,
            posted_by=request.user,
        )
    except StockCount.DoesNotExist as exc:
        raise HttpError(404, 'Stock count not found') from exc
    except InventoryRuleViolation as exc:
        raise HttpError(409, str(exc)) from exc
    return _stock_count_output(_stock_count_for_user(request, count_id))
