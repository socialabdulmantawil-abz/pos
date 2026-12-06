from decimal import Decimal
from datetime import datetime
from uuid import UUID

from django.db import transaction
from django.db import models
from django.http import HttpRequest
from django.utils import timezone
from ninja import Query, Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import Field

from accounts.models import User
from core.permissions import require_roles
from core.security import require_csrf_token
from organizations.models import Branch

from .models import Barcode, Category, Price, Product, ProductUnit


router = Router()
PRODUCT_EDITORS = (User.ROLE_OWNER, User.ROLE_MANAGER, User.ROLE_STOCK_CLERK)


class CategoryInput(Schema):
    name: str = Field(min_length=1, max_length=200)


class CategoryOutput(Schema):
    id: UUID
    name: str


class ProductInput(Schema):
    sku: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=300)
    name_fil: str = Field(default='', max_length=300)
    category_id: UUID
    base_unit: str = Field(min_length=1, max_length=10)
    sold_by_weight: bool = False
    vat_status: str = Product.VATABLE
    discount_type: str = Product.DISCOUNT_NONE
    is_active: bool = True


class ProductOutput(Schema):
    id: UUID
    sku: str
    name: str
    name_fil: str
    category_id: UUID
    base_unit: str
    sold_by_weight: bool
    vat_status: str
    discount_type: str
    is_active: bool


class ProductUnitInput(Schema):
    name: str = Field(min_length=1, max_length=100)
    factor: Decimal = Field(gt=0)
    is_base: bool = False


class ProductUnitOutput(Schema):
    id: UUID
    name: str
    factor: Decimal
    is_base: bool


class BarcodeInput(Schema):
    code: str = Field(min_length=1)


class BarcodeOutput(Schema):
    id: UUID
    code: str
    product_unit_id: UUID


class PriceInput(Schema):
    tier: str
    min_qty: Decimal = Field(gt=0)
    amount: Decimal = Field(gt=0)
    branch_id: UUID | None = None
    effective_from: str | None = None


class PriceOutput(Schema):
    id: UUID
    tier: str
    min_qty: Decimal
    amount: Decimal
    branch_id: UUID | None
    effective_from: datetime


class BarcodeLookupOutput(Schema):
    product_id: UUID
    product_sku: str
    product_name: str
    unit_id: UUID
    unit_name: str
    factor: Decimal
    prices: list[PriceOutput]


class ProductListFilters(Schema):
    search: str = ''
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


def _category_for_business(category_id: UUID, business_id: UUID) -> Category:
    try:
        return Category.objects.get(id=category_id, business_id=business_id)
    except Category.DoesNotExist as exc:
        raise HttpError(404, 'Category not found') from exc


def _product_for_business(product_id: UUID, business_id: UUID) -> Product:
    try:
        return Product.objects.get(id=product_id, business_id=business_id)
    except Product.DoesNotExist as exc:
        raise HttpError(404, 'Product not found') from exc


def _unit_for_business(unit_id: UUID, business_id: UUID) -> ProductUnit:
    try:
        return ProductUnit.objects.select_related('product').get(
            id=unit_id,
            business_id=business_id,
        )
    except ProductUnit.DoesNotExist as exc:
        raise HttpError(404, 'Product unit not found') from exc


def _validate_product_choices(payload: ProductInput) -> None:
    if payload.vat_status not in dict(Product.VAT_STATUS_CHOICES):
        raise HttpError(400, 'Invalid VAT status')
    if payload.discount_type not in dict(Product.DISCOUNT_TYPE_CHOICES):
        raise HttpError(400, 'Invalid discount type')
    if payload.sold_by_weight and payload.base_unit.lower() != 'kg':
        raise HttpError(400, 'Weighed products must use kg as the base unit')


@router.get('/categories', response=list[CategoryOutput], auth=django_auth)
def list_categories(request: HttpRequest):
    return Category.objects.filter(business_id=request.user.business_id).order_by('name')


@router.post('/categories', response=CategoryOutput, auth=django_auth)
def create_category(request: HttpRequest, payload: CategoryInput):
    require_csrf_token(request)
    require_roles(request.user, User.ROLE_OWNER)
    if Category.objects.filter(
        business_id=request.user.business_id,
        name__iexact=payload.name,
    ).exists():
        raise HttpError(409, 'Category already exists')
    return Category.objects.create(
        business=request.user.business,
        name=payload.name,
    )


@router.get('/products', response=list[ProductOutput], auth=django_auth)
def list_products(request: HttpRequest, filters: Query[ProductListFilters]):
    products = Product.objects.filter(business_id=request.user.business_id)
    if filters.search:
        products = products.filter(
            models.Q(sku__icontains=filters.search)
            | models.Q(name__icontains=filters.search)
            | models.Q(name_fil__icontains=filters.search)
            | models.Q(units__barcodes__code__icontains=filters.search)
        ).distinct()
    return products.order_by('sku')[filters.offset:filters.offset + filters.limit]


@router.post('/products', response=ProductOutput, auth=django_auth)
def create_product(request: HttpRequest, payload: ProductInput):
    require_csrf_token(request)
    require_roles(request.user, *PRODUCT_EDITORS)
    _validate_product_choices(payload)
    category = _category_for_business(payload.category_id, request.user.business_id)
    if Product.objects.filter(
        business_id=request.user.business_id,
        sku=payload.sku,
    ).exists():
        raise HttpError(409, 'SKU already exists')

    return Product.objects.create(
        business=request.user.business,
        sku=payload.sku,
        name=payload.name,
        name_fil=payload.name_fil,
        category=category,
        base_unit=payload.base_unit,
        sold_by_weight=payload.sold_by_weight,
        vat_status=payload.vat_status,
        discount_type=payload.discount_type,
        is_active=payload.is_active,
    )


@router.get('/products/{product_id}', response=ProductOutput, auth=django_auth)
def get_product(request: HttpRequest, product_id: UUID):
    return _product_for_business(product_id, request.user.business_id)


@router.patch('/products/{product_id}', response=ProductOutput, auth=django_auth)
def update_product(request: HttpRequest, product_id: UUID, payload: ProductInput):
    require_csrf_token(request)
    require_roles(request.user, *PRODUCT_EDITORS)
    _validate_product_choices(payload)
    product = _product_for_business(product_id, request.user.business_id)
    category = _category_for_business(payload.category_id, request.user.business_id)

    if Product.objects.filter(
        business_id=request.user.business_id,
        sku=payload.sku,
    ).exclude(id=product.id).exists():
        raise HttpError(409, 'SKU already exists')

    product.sku = payload.sku
    product.name = payload.name
    product.name_fil = payload.name_fil
    product.category = category
    product.base_unit = payload.base_unit
    product.sold_by_weight = payload.sold_by_weight
    product.vat_status = payload.vat_status
    product.discount_type = payload.discount_type
    product.is_active = payload.is_active
    product.save()
    return product


@router.post('/products/{product_id}/units', response=ProductUnitOutput, auth=django_auth)
def create_unit(request: HttpRequest, product_id: UUID, payload: ProductUnitInput):
    require_csrf_token(request)
    require_roles(request.user, *PRODUCT_EDITORS)
    product = _product_for_business(product_id, request.user.business_id)
    if ProductUnit.objects.filter(
        product=product,
        name__iexact=payload.name,
    ).exists():
        raise HttpError(409, 'Unit name already exists')
    if payload.is_base and ProductUnit.objects.filter(
        product=product,
        is_base=True,
    ).exists():
        raise HttpError(409, 'A base unit already exists')
    if payload.is_base and payload.factor != Decimal('1'):
        raise HttpError(400, 'Base unit factor must be 1')

    return ProductUnit.objects.create(
        business=request.user.business,
        product=product,
        name=payload.name,
        factor=payload.factor,
        is_base=payload.is_base,
    )


@router.post('/units/{unit_id}/barcodes', response=BarcodeOutput, auth=django_auth)
def create_barcode(request: HttpRequest, unit_id: UUID, payload: BarcodeInput):
    require_csrf_token(request)
    require_roles(request.user, *PRODUCT_EDITORS)
    unit = _unit_for_business(unit_id, request.user.business_id)
    if Barcode.objects.filter(
        business_id=request.user.business_id,
        code=payload.code,
    ).exists():
        raise HttpError(409, 'Barcode already exists')
    return Barcode.objects.create(
        business=request.user.business,
        product_unit=unit,
        code=payload.code,
    )


def _can_change_prices(user: User) -> bool:
    return user.role == User.ROLE_OWNER or user.can_change_prices


@router.post('/units/{unit_id}/prices', response=PriceOutput, auth=django_auth)
def create_price(request: HttpRequest, unit_id: UUID, payload: PriceInput):
    require_csrf_token(request)
    if not _can_change_prices(request.user):
        raise HttpError(403, 'You are not authorized to change prices')
    unit = _unit_for_business(unit_id, request.user.business_id)
    if payload.tier not in dict(Price.TIER_CHOICES):
        raise HttpError(400, 'Invalid price tier')

    branch = None
    if payload.branch_id is not None:
        try:
            branch = Branch.objects.get(
                id=payload.branch_id,
                business_id=request.user.business_id,
            )
        except Branch.DoesNotExist as exc:
            raise HttpError(400, 'Branch must belong to your business') from exc

    effective_from = timezone.now()
    if payload.effective_from:
        effective_from = datetime.fromisoformat(payload.effective_from)
        if timezone.is_naive(effective_from):
            effective_from = timezone.make_aware(effective_from)

    if Price.objects.filter(
        business_id=request.user.business_id,
        product_unit=unit,
        branch=branch,
        tier=payload.tier,
        min_qty=payload.min_qty,
        effective_from=effective_from,
    ).exists():
        raise HttpError(409, 'Price already exists for this effective date')

    return Price.objects.create(
        business=request.user.business,
        product_unit=unit,
        branch=branch,
        tier=payload.tier,
        min_qty=payload.min_qty,
        amount=payload.amount,
        effective_from=effective_from,
        created_by=request.user,
    )


@router.get('/barcodes/{code}', response=BarcodeLookupOutput, auth=django_auth)
def lookup_barcode(request: HttpRequest, code: str):
    try:
        barcode = Barcode.objects.select_related(
            'product_unit',
            'product_unit__product',
        ).get(
            business_id=request.user.business_id,
            code=code,
        )
    except Barcode.DoesNotExist as exc:
        raise HttpError(404, 'Barcode not found') from exc

    unit = barcode.product_unit
    product = unit.product
    prices = Price.objects.filter(
        business_id=request.user.business_id,
        product_unit=unit,
    ).order_by('-effective_from', '-min_qty')
    return {
        'product_id': product.id,
        'product_sku': product.sku,
        'product_name': product.name,
        'unit_id': unit.id,
        'unit_name': unit.name,
        'factor': unit.factor,
        'prices': list(prices),
    }
