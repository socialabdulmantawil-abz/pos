import csv
from datetime import datetime
from decimal import Decimal
from io import TextIOWrapper
from uuid import UUID

from django.db import models, transaction
from django.http import HttpRequest
from django.utils import timezone
from ninja import Query, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile
from ninja.security import django_auth
from pydantic import Field

from accounts.models import User
from core.permissions import require_roles
from core.security import require_csrf_token
from organizations.models import Branch

from .models import Barcode, Category, Price, Product, ProductUnit, UnitCost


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


class ProductCatalogInput(ProductInput):
    sku: str = Field(default='', max_length=100)
    barcode: str = ''
    cost: Decimal | None = Field(default=None, ge=0)
    retail_price: Decimal | None = Field(default=None, gt=0)
    wholesale_min_qty: Decimal | None = Field(default=None, gt=0)
    wholesale_price: Decimal | None = Field(default=None, gt=0)
    case_name: str = Field(default='', max_length=100)
    case_factor: Decimal | None = Field(default=None, gt=0)
    case_retail_price: Decimal | None = Field(default=None, gt=0)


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


class ProductListOutput(Schema):
    id: UUID
    sku: str
    name: str
    name_fil: str
    category: str
    category_id: UUID
    base_unit: str
    barcode: str
    cost: Decimal | None
    retail_price: Decimal | None
    wholesale_min_qty: Decimal | None
    wholesale_price: Decimal | None
    case_name: str
    case_factor: Decimal | None
    case_retail_price: Decimal | None
    discount_type: str
    vat_status: str
    sold_by_weight: bool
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
    barcode: str = ''
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class ProductSkuOutput(Schema):
    sku: str


class ImportProductRow(Schema):
    row_number: int
    sku: str
    name: str
    name_fil: str = ''
    category: str
    base_unit: str
    barcode: str = ''
    cost: str = ''
    retail_price: str
    wholesale_min_qty: str = ''
    wholesale_price: str = ''
    case_name: str = ''
    case_factor: str = ''
    case_retail_price: str = ''
    discount_type: str = 'none'
    vat_status: str = 'vatable'


class ImportPreviewOutput(Schema):
    valid: bool
    rows: list[ImportProductRow]
    errors: list[str]


class ImportCommitInput(Schema):
    rows: list[ImportProductRow]


class ImportCommitOutput(Schema):
    imported: int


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


def _next_product_sku(business_id: UUID) -> str:
    highest = 0
    for sku in Product.objects.filter(
        business_id=business_id,
        sku__istartswith='ITEM-',
    ).values_list('sku', flat=True):
        sequence = sku[5:]
        if sequence.isdigit():
            highest = max(highest, int(sequence))
    return f'ITEM-{highest + 1:03d}'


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


def _product_list_rows(
    business_id: UUID,
    products: list[Product],
) -> list[dict]:
    product_ids = [product.id for product in products]
    now = timezone.now()
    units = list(
        ProductUnit.objects.filter(
            business_id=business_id,
            product_id__in=product_ids,
        ).order_by('-is_base', 'created_at', 'id')
    )
    base_units = {}
    case_units = {}
    product_units = {}
    for unit in units:
        product_units.setdefault(unit.product_id, []).append(unit)
        if unit.is_base:
            base_units[unit.product_id] = unit
        elif unit.product_id not in case_units:
            case_units[unit.product_id] = unit

    unit_ids = [unit.id for unit in units]
    barcode_by_unit = {}
    for barcode in Barcode.objects.filter(
        business_id=business_id,
        product_unit_id__in=unit_ids,
    ).order_by('created_at', 'id'):
        barcode_by_unit.setdefault(barcode.product_unit_id, barcode.code)

    retail_by_unit = {}
    wholesale_by_unit = {}
    prices = Price.objects.filter(
        business_id=business_id,
        product_unit_id__in=unit_ids,
        branch__isnull=True,
        effective_from__lte=now,
    ).order_by('-effective_from', '-id')
    for price in prices:
        if price.tier == Price.RETAIL:
            retail_by_unit.setdefault(price.product_unit_id, price)
        elif price.tier == Price.WHOLESALE:
            wholesale_by_unit.setdefault(price.product_unit_id, price)

    cost_by_product = {}
    for cost in UnitCost.objects.filter(
        business_id=business_id,
        product_id__in=product_ids,
        effective_from__lte=now,
    ).order_by('-effective_from', '-id'):
        cost_by_product.setdefault(cost.product_id, cost)

    rows = []
    for product in products:
        base_unit = base_units.get(product.id)
        case_unit = case_units.get(product.id)
        barcode = ''
        if base_unit and base_unit.id in barcode_by_unit:
            barcode = barcode_by_unit[base_unit.id]
        else:
            for unit in product_units.get(product.id, []):
                if unit.id in barcode_by_unit:
                    barcode = barcode_by_unit[unit.id]
                    break
        retail = retail_by_unit.get(base_unit.id) if base_unit else None
        wholesale = wholesale_by_unit.get(base_unit.id) if base_unit else None
        case_retail = (
            retail_by_unit.get(case_unit.id) if case_unit else None
        )
        cost = cost_by_product.get(product.id)
        rows.append(
            {
                'id': product.id,
                'sku': product.sku,
                'name': product.name,
                'name_fil': product.name_fil,
                'category': product.category.name,
                'category_id': product.category_id,
                'base_unit': product.base_unit,
                'barcode': barcode,
                'cost': cost.amount if cost else None,
                'retail_price': retail.amount if retail else None,
                'wholesale_min_qty': (
                    wholesale.min_qty if wholesale else None
                ),
                'wholesale_price': wholesale.amount if wholesale else None,
                'case_name': case_unit.name if case_unit else '',
                'case_factor': case_unit.factor if case_unit else None,
                'case_retail_price': (
                    case_retail.amount if case_retail else None
                ),
                'discount_type': product.discount_type,
                'vat_status': product.vat_status,
                'sold_by_weight': product.sold_by_weight,
                'is_active': product.is_active,
            }
        )
    return rows


@router.get('/products', response=list[ProductListOutput], auth=django_auth)
def list_products(request: HttpRequest, filters: Query[ProductListFilters]):
    products = Product.objects.filter(
        business_id=request.user.business_id,
    ).select_related('category')
    if filters.search:
        products = products.filter(
            models.Q(sku__icontains=filters.search)
            | models.Q(name__icontains=filters.search)
            | models.Q(name_fil__icontains=filters.search)
            | models.Q(units__barcodes__code__icontains=filters.search)
        ).distinct()
    if filters.barcode:
        products = products.filter(
            units__barcodes__code__icontains=filters.barcode.strip()
        ).distinct()
    page = list(
        products.order_by('sku')[filters.offset:filters.offset + filters.limit]
    )
    return _product_list_rows(request.user.business_id, page)


@router.get('/products/next-sku', response=ProductSkuOutput, auth=django_auth)
def next_product_sku(request: HttpRequest):
    require_roles(request.user, *PRODUCT_EDITORS)
    return {'sku': _next_product_sku(request.user.business_id)}


def _save_product_catalog(request: HttpRequest, payload: ProductCatalogInput, product: Product | None = None):
    _validate_product_choices(payload)
    if bool(payload.case_name) != bool(payload.case_factor):
        raise HttpError(400, 'Case name and case quantity are required together')
    if payload.wholesale_price is not None and payload.wholesale_min_qty not in (None, Decimal('25')):
        raise HttpError(400, 'Wholesale minimum quantity must be 25')
    if payload.case_retail_price is not None and not payload.case_name and product is None:
        raise HttpError(400, 'Add a case name and quantity for the case retail price')

    if product is None:
        Product.objects.select_for_update().filter(
            business_id=request.user.business_id,
        ).order_by('-created_at', '-id').first()
        payload.sku = _next_product_sku(request.user.business_id)
    else:
        payload.sku = payload.sku.strip().upper()
    payload.name = payload.name.strip().upper()
    payload.name_fil = payload.name_fil.strip().upper()
    payload.base_unit = payload.base_unit.strip().lower()
    payload.case_name = payload.case_name.strip().upper()
    payload.barcode = payload.barcode.strip()
    if not payload.sku or not payload.name or not payload.base_unit:
        raise HttpError(400, 'SKU, product name, and base unit are required')
    if request.user.role == User.ROLE_STOCK_CLERK and payload.discount_type != Product.DISCOUNT_NONE:
        raise HttpError(403, 'Only owners and managers may configure discounts')

    category = _category_for_business(payload.category_id, request.user.business_id)
    old_values = _product_list_rows(request.user.business_id, [product])[0] if product else None
    prices_changed = any(
        value is not None and (old_values is None or value != old_values[field])
        for value, field in (
            (payload.retail_price, 'retail_price'),
            (payload.wholesale_price, 'wholesale_price'),
            (payload.case_retail_price, 'case_retail_price'),
        )
    )
    cost_changed = payload.cost is not None and (old_values is None or payload.cost != old_values['cost'])
    if prices_changed and not _can_change_prices(request.user):
        raise HttpError(403, 'You are not authorized to change prices')
    if cost_changed and request.user.role != User.ROLE_OWNER:
        raise HttpError(403, 'Only owners may configure product costs')

    if Product.objects.filter(business_id=request.user.business_id, sku__iexact=payload.sku).exclude(
        id=product.id if product else None
    ).exists():
        raise HttpError(409, 'SKU already exists')

    if product is None:
        product = Product.objects.create(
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
    else:
        if request.user.role == User.ROLE_STOCK_CLERK and payload.discount_type != product.discount_type:
            raise HttpError(403, 'Only owners and managers may configure discounts')
        if product.base_unit != payload.base_unit:
            from inventory.models import InventoryBalance

            if InventoryBalance.objects.filter(product=product).exists():
                raise HttpError(409, 'Product base unit cannot change after inventory is initialized')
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

    base_unit, _ = ProductUnit.objects.get_or_create(
        business=request.user.business,
        product=product,
        is_base=True,
        defaults={'name': payload.base_unit, 'factor': Decimal('1')},
    )
    if base_unit.name != payload.base_unit:
        base_unit.name = payload.base_unit
        base_unit.factor = Decimal('1')
        base_unit.save(update_fields=['name', 'factor', 'updated_at'])

    barcode = Barcode.objects.filter(
        business_id=request.user.business_id,
        product_unit=base_unit,
    ).order_by('created_at', 'id').first()
    if payload.barcode:
        if Barcode.objects.filter(business_id=request.user.business_id, code=payload.barcode).exclude(
            id=barcode.id if barcode else None
        ).exists():
            raise HttpError(409, 'Barcode already exists')
        if barcode:
            barcode.code = payload.barcode
            barcode.save(update_fields=['code', 'updated_at'])
        else:
            Barcode.objects.create(business=request.user.business, product_unit=base_unit, code=payload.barcode)
    elif barcode and old_values is not None:
        barcode.delete()

    case_unit = ProductUnit.objects.filter(
        business_id=request.user.business_id,
        product=product,
        is_base=False,
    ).order_by('created_at', 'id').first()
    if payload.case_name:
        if case_unit:
            if ProductUnit.objects.filter(product=product, name__iexact=payload.case_name).exclude(id=case_unit.id).exists():
                raise HttpError(409, 'Case unit name already exists')
            case_unit.name = payload.case_name
            case_unit.factor = payload.case_factor
            case_unit.save(update_fields=['name', 'factor', 'updated_at'])
        else:
            case_unit = ProductUnit.objects.create(
                business=request.user.business,
                product=product,
                name=payload.case_name,
                factor=payload.case_factor,
                is_base=False,
            )

    now = timezone.now()
    for unit, tier, amount, minimum in (
        (base_unit, Price.RETAIL, payload.retail_price, Decimal('1')),
        (base_unit, Price.WHOLESALE, payload.wholesale_price, Decimal('25')),
        (case_unit, Price.RETAIL, payload.case_retail_price, Decimal('1')),
    ):
        if unit is None or amount is None:
            continue
        current_price = Price.objects.filter(
            business_id=request.user.business_id,
            product_unit=unit,
            branch__isnull=True,
            tier=tier,
            min_qty=minimum,
            effective_from__lte=now,
        ).order_by('-effective_from', '-id').first()
        if current_price is None or current_price.amount != amount:
            Price.objects.create(
                business=request.user.business,
                product_unit=unit,
                branch=None,
                tier=tier,
                min_qty=minimum,
                amount=amount,
                effective_from=now,
                created_by=request.user,
            )

    if payload.cost is not None:
        current_cost = UnitCost.objects.filter(
            business_id=request.user.business_id,
            product=product,
            effective_from__lte=now,
        ).order_by('-effective_from', '-id').first()
        if current_cost is None or current_cost.amount != payload.cost:
            UnitCost.objects.create(
                business=request.user.business,
                product=product,
                amount=payload.cost,
                effective_from=now,
                created_by=request.user,
            )

    return _product_list_rows(request.user.business_id, [product])[0]


@router.post('/products/catalog', response=ProductListOutput, auth=django_auth)
@transaction.atomic
def create_product_catalog(request: HttpRequest, payload: ProductCatalogInput):
    require_csrf_token(request)
    require_roles(request.user, *PRODUCT_EDITORS)
    return _save_product_catalog(request, payload)


@router.patch('/products/{product_id}/catalog', response=ProductListOutput, auth=django_auth)
@transaction.atomic
def update_product_catalog(request: HttpRequest, product_id: UUID, payload: ProductCatalogInput):
    require_csrf_token(request)
    require_roles(request.user, *PRODUCT_EDITORS)
    product = _product_for_business(product_id, request.user.business_id)
    return _save_product_catalog(request, payload, product)


@router.post('/products', response=ProductOutput, auth=django_auth)
def create_product(request: HttpRequest, payload: ProductInput):
    require_csrf_token(request)
    require_roles(request.user, *PRODUCT_EDITORS)
    _validate_product_choices(payload)
    if (
        request.user.role == User.ROLE_STOCK_CLERK
        and payload.discount_type != Product.DISCOUNT_NONE
    ):
        raise HttpError(403, 'Only owners and managers may configure discounts')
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
@transaction.atomic
def update_product(request: HttpRequest, product_id: UUID, payload: ProductInput):
    require_csrf_token(request)
    require_roles(request.user, *PRODUCT_EDITORS)
    _validate_product_choices(payload)
    product = _product_for_business(product_id, request.user.business_id)
    product = Product.objects.select_for_update().get(id=product.id)
    category = _category_for_business(payload.category_id, request.user.business_id)
    if (
        request.user.role == User.ROLE_STOCK_CLERK
        and payload.discount_type != product.discount_type
    ):
        raise HttpError(403, 'Only owners and managers may configure discounts')

    if product.base_unit != payload.base_unit:
        from inventory.models import InventoryBalance

        if InventoryBalance.objects.filter(product=product).exists():
            raise HttpError(
                409,
                'Product base unit cannot change after inventory is initialized',
            )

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
    if (
        payload.tier == Price.WHOLESALE
        and payload.min_qty != Decimal('25')
    ):
        raise HttpError(400, 'Wholesale minimum quantity must be 25')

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


REQUIRED_IMPORT_COLUMNS = ('sku', 'name', 'category', 'base_unit', 'retail_price')
IMPORT_DISCOUNT_TYPES = dict(Product.DISCOUNT_TYPE_CHOICES)
IMPORT_VAT_STATUSES = dict(Product.VAT_STATUS_CHOICES)


def _decimal_value(value: str, label: str, row_number: int, errors: list[str],
                   minimum: Decimal | None = None) -> Decimal | None:
    try:
        parsed = Decimal(value)
        if not parsed.is_finite():
            raise ValueError
        if minimum is not None and parsed < minimum:
            raise ValueError
        return parsed
    except (ArithmeticError, ValueError):
        errors.append(f'Row {row_number}: invalid {label}')
        return None


def _validate_import_rows(
    request: HttpRequest,
    rows: list[dict],
) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    normalized: list[dict] = []
    seen_skus: set[str] = set()
    seen_barcodes: set[str] = set()

    for raw in rows:
        row_number = int(raw['row_number'])
        sku = str(raw.get('sku', '')).strip()
        name = str(raw.get('name', '')).strip()
        category = str(raw.get('category', '')).strip()
        base_unit = str(raw.get('base_unit', '')).strip().lower()
        barcode = str(raw.get('barcode', '')).strip()
        discount_type = str(raw.get('discount_type', 'none')).strip().lower() or 'none'
        vat_status = str(raw.get('vat_status', 'vatable')).strip().lower() or 'vatable'

        if not sku:
            errors.append(f'Row {row_number}: sku is required')
        if not name:
            errors.append(f'Row {row_number}: name is required')
        if not category:
            errors.append(f'Row {row_number}: category is required')
        if not base_unit:
            errors.append(f'Row {row_number}: base_unit is required')
        if sku in seen_skus:
            errors.append(f'Row {row_number}: duplicate SKU {sku}')
        seen_skus.add(sku)
        if sku and Product.objects.filter(
            business_id=request.user.business_id,
            sku=sku,
        ).exists():
            errors.append(f'Row {row_number}: SKU {sku} already exists')

        if discount_type not in IMPORT_DISCOUNT_TYPES:
            errors.append(f'Row {row_number}: invalid discount_type')
        if vat_status not in IMPORT_VAT_STATUSES:
            errors.append(f'Row {row_number}: invalid vat_status')
        if base_unit == 'kg':
            sold_by_weight = True
        else:
            sold_by_weight = False

        retail = _decimal_value(
            str(raw.get('retail_price', '')),
            'retail_price',
            row_number,
            errors,
            Decimal('0.01'),
        )
        cost = None
        if str(raw.get('cost', '')).strip():
            cost = _decimal_value(
                str(raw['cost']).strip(),
                'cost',
                row_number,
                errors,
                Decimal('0'),
            )

        wholesale_min_qty = None
        wholesale_price = None
        wholesale_min_text = str(raw.get('wholesale_min_qty', '')).strip()
        wholesale_price_text = str(raw.get('wholesale_price', '')).strip()
        if bool(wholesale_min_text) != bool(wholesale_price_text):
            errors.append(
                f'Row {row_number}: wholesale_price and wholesale_min_qty must be used together'
            )
        if wholesale_min_text:
            wholesale_min_qty = _decimal_value(
                wholesale_min_text,
                'wholesale_min_qty',
                row_number,
                errors,
                Decimal('0.001'),
            )
            if (
                wholesale_min_qty is not None
                and wholesale_min_qty != Decimal('25')
            ):
                errors.append(
                    f'Row {row_number}: wholesale_min_qty must be 25'
                )
            wholesale_price = _decimal_value(
                wholesale_price_text,
                'wholesale_price',
                row_number,
                errors,
                Decimal('0.01'),
            )

        case_name = str(raw.get('case_name', '')).strip()
        case_factor_text = str(raw.get('case_factor', '')).strip()
        case_retail_text = str(raw.get('case_retail_price', '')).strip()
        case_values = (case_name, case_factor_text, case_retail_text)
        if any(case_values) and not all(case_values):
            errors.append(
                f'Row {row_number}: case_name, case_factor and case_retail_price must be used together'
            )
        case_factor = None
        case_retail = None
        if all(case_values):
            case_factor = _decimal_value(
                case_factor_text,
                'case_factor',
                row_number,
                errors,
                Decimal('0.001'),
            )
            case_retail = _decimal_value(
                case_retail_text,
                'case_retail_price',
                row_number,
                errors,
                Decimal('0.01'),
            )

        if barcode:
            if barcode in seen_barcodes:
                errors.append(f'Row {row_number}: duplicate barcode {barcode}')
            seen_barcodes.add(barcode)
            if Barcode.objects.filter(
                business_id=request.user.business_id,
                code=barcode,
            ).exists():
                errors.append(f'Row {row_number}: barcode {barcode} already exists')

        normalized.append({
            'row_number': row_number,
            'sku': sku,
            'name': name,
            'name_fil': str(raw.get('name_fil', '')).strip(),
            'category': category,
            'base_unit': base_unit,
            'sold_by_weight': sold_by_weight,
            'barcode': barcode,
            'cost': cost,
            'retail_price': retail,
            'wholesale_min_qty': wholesale_min_qty,
            'wholesale_price': wholesale_price,
            'case_name': case_name,
            'case_factor': case_factor,
            'case_retail_price': case_retail,
            'discount_type': discount_type,
            'vat_status': vat_status,
        })
    return normalized, errors


@router.post('/imports/products/preview', response=ImportPreviewOutput, auth=django_auth)
def preview_product_import(request: HttpRequest, file: UploadedFile):
    require_csrf_token(request)
    require_roles(request.user, User.ROLE_OWNER)
    errors: list[str] = []
    try:
        text_file = TextIOWrapper(file.file, encoding='utf-8-sig', newline='')
        reader = csv.DictReader(text_file)
        headers = set(reader.fieldnames or [])
        missing = [column for column in REQUIRED_IMPORT_COLUMNS if column not in headers]
        if missing:
            raise HttpError(
                400,
                'Missing required columns: ' + ', '.join(missing),
            )
        rows = []
        for row_number, raw in enumerate(reader, start=2):
            raw = {key.strip(): (value or '').strip() for key, value in raw.items() if key}
            raw['row_number'] = row_number
            rows.append(raw)
    except UnicodeDecodeError as exc:
        raise HttpError(400, 'CSV file must be UTF-8 encoded') from exc

    normalized, validation_errors = _validate_import_rows(request, rows)
    errors.extend(validation_errors)
    preview_rows = [
        {
            'row_number': row['row_number'],
            'sku': row['sku'],
            'name': row['name'],
            'name_fil': row['name_fil'],
            'category': row['category'],
            'base_unit': row['base_unit'],
            'barcode': row['barcode'],
            'cost': '' if row['cost'] is None else str(row['cost']),
            'retail_price': '' if row['retail_price'] is None else str(row['retail_price']),
            'wholesale_min_qty': '' if row['wholesale_min_qty'] is None else str(row['wholesale_min_qty']),
            'wholesale_price': '' if row['wholesale_price'] is None else str(row['wholesale_price']),
            'case_name': row['case_name'],
            'case_factor': '' if row['case_factor'] is None else str(row['case_factor']),
            'case_retail_price': '' if row['case_retail_price'] is None else str(row['case_retail_price']),
            'discount_type': row['discount_type'],
            'vat_status': row['vat_status'],
        }
        for row in normalized
    ]
    return {'valid': not errors, 'rows': preview_rows, 'errors': errors}


@router.post('/imports/products/commit', response=ImportCommitOutput, auth=django_auth)
def commit_product_import(request: HttpRequest, payload: ImportCommitInput):
    require_csrf_token(request)
    require_roles(request.user, User.ROLE_OWNER)
    raw_rows = [row.dict() for row in payload.rows]
    normalized, errors = _validate_import_rows(request, raw_rows)
    if errors:
        raise HttpError(400, 'Import validation failed: ' + '; '.join(errors))

    effective_from = timezone.now()
    with transaction.atomic():
        imported = 0
        for row in normalized:
            category = Category.objects.filter(
                business_id=request.user.business_id,
                name__iexact=row['category'],
            ).first()
            if category is None:
                category = Category.objects.create(
                    business=request.user.business,
                    name=row['category'],
                )

            product = Product.objects.create(
                business=request.user.business,
                sku=row['sku'],
                name=row['name'],
                name_fil=row['name_fil'],
                category=category,
                base_unit=row['base_unit'],
                sold_by_weight=row['sold_by_weight'],
                vat_status=row['vat_status'],
                discount_type=row['discount_type'],
                is_active=True,
            )

            base_unit = ProductUnit.objects.create(
                business=request.user.business,
                product=product,
                name=row['base_unit'],
                factor=Decimal('1'),
                is_base=True,
            )
            if row['barcode']:
                Barcode.objects.create(
                    business=request.user.business,
                    product_unit=base_unit,
                    code=row['barcode'],
                )

            Price.objects.create(
                business=request.user.business,
                product_unit=base_unit,
                branch=None,
                tier=Price.RETAIL,
                min_qty=Decimal('1'),
                amount=row['retail_price'],
                effective_from=effective_from,
                created_by=request.user,
            )
            if row['wholesale_price'] is not None:
                Price.objects.create(
                    business=request.user.business,
                    product_unit=base_unit,
                    branch=None,
                    tier=Price.WHOLESALE,
                    min_qty=row['wholesale_min_qty'],
                    amount=row['wholesale_price'],
                    effective_from=effective_from,
                    created_by=request.user,
                )
            if row['cost'] is not None:
                UnitCost.objects.create(
                    business=request.user.business,
                    product=product,
                    amount=row['cost'],
                    effective_from=effective_from,
                    created_by=request.user,
                )
            if row['case_name']:
                case_unit = ProductUnit.objects.create(
                    business=request.user.business,
                    product=product,
                    name=row['case_name'],
                    factor=row['case_factor'],
                    is_base=False,
                )
                Price.objects.create(
                    business=request.user.business,
                    product_unit=case_unit,
                    branch=None,
                    tier=Price.RETAIL,
                    min_qty=Decimal('1'),
                    amount=row['case_retail_price'],
                    effective_from=effective_from,
                    created_by=request.user,
                )
            imported += 1
    return {'imported': imported}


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
