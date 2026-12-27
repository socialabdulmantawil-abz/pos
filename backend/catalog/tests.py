from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.utils import timezone

from accounts.models import User, UserBranch
from catalog.credit import has_paid_required_utang, increased_utang_limit
from catalog.models import (
    Barcode,
    Category,
    Price,
    Product,
    ProductUnit,
    UnitCost,
)
from organizations.models import Branch, Business
from inventory.models import InventoryBalance, InventoryMovement
from sales.models import DiscountUsage, Sale


class ProductUniquenessTests(TestCase):
    def setUp(self):
        self.business = Business.objects.create(code='STORE-A', name='Store A')
        self.category = Category.objects.create(
            business=self.business,
            name='Groceries',
        )

    def test_duplicate_sku_is_rejected_in_one_business(self):
        Product.objects.create(
            business=self.business,
            sku='SKU-001',
            name='Rice',
            category=self.category,
            base_unit='kg',
            sold_by_weight=True,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Product.objects.create(
                    business=self.business,
                    sku='SKU-001',
                    name='Other Rice',
                    category=self.category,
                    base_unit='kg',
                    sold_by_weight=True,
                )


class CatalogAPITests(TestCase):
    def setUp(self):
        self.client = Client()
        self.business = Business.objects.create(code='STORE-A', name='Store A')
        self.other_business = Business.objects.create(code='STORE-B', name='Store B')
        self.owner = User.objects.create_user(
            employee_number='OWNER',
            business=self.business,
            pin='123456',
            full_name='Owner',
            role=User.ROLE_OWNER,
        )
        self.manager = User.objects.create_user(
            employee_number='MGR-001',
            business=self.business,
            pin='123456',
            full_name='Manager',
            role=User.ROLE_MANAGER,
        )
        self.cashier = User.objects.create_user(
            employee_number='CASH-001',
            business=self.business,
            pin='123456',
            full_name='Cashier',
            role=User.ROLE_CASHIER,
        )
        self.category = Category.objects.create(
            business=self.business,
            name='Groceries',
        )
        self.branch = Branch.objects.create(
            business=self.business,
            code='MAIN',
            name='Main',
            is_main=True,
        )
        UserBranch.objects.create(
            business=self.business,
            user=self.manager,
            branch=self.branch,
        )

    def create_product(self, sku='SKU-001', name='Rice'):
        return Product.objects.create(
            business=self.business,
            sku=sku,
            name=name,
            category=self.category,
            base_unit='kg',
            sold_by_weight=True,
        )

    def test_product_list_returns_table_fields(self):
        product = self.create_product()
        base_unit = ProductUnit.objects.create(
            business=self.business,
            product=product,
            name='kg',
            factor=Decimal('1'),
            is_base=True,
        )
        case_unit = ProductUnit.objects.create(
            business=self.business,
            product=product,
            name='sack',
            factor=Decimal('25'),
            is_base=False,
        )
        Barcode.objects.create(
            business=self.business,
            product_unit=base_unit,
            code='480000000001',
        )
        now = timezone.now()
        Price.objects.create(
            business=self.business,
            product_unit=base_unit,
            tier=Price.RETAIL,
            min_qty=Decimal('1'),
            amount=Decimal('85.50'),
            effective_from=now,
            created_by=self.owner,
        )
        Price.objects.create(
            business=self.business,
            product_unit=base_unit,
            tier=Price.WHOLESALE,
            min_qty=Decimal('25'),
            amount=Decimal('80.00'),
            effective_from=now,
            created_by=self.owner,
        )
        Price.objects.create(
            business=self.business,
            product_unit=case_unit,
            tier=Price.RETAIL,
            min_qty=Decimal('1'),
            amount=Decimal('2000.00'),
            effective_from=now,
            created_by=self.owner,
        )
        UnitCost.objects.create(
            business=self.business,
            product=product,
            amount=Decimal('75.0000'),
            effective_from=now,
            created_by=self.owner,
        )
        self.client.force_login(self.owner)

        response = self.client.get('/api/v1/products')

        self.assertEqual(response.status_code, 200)
        row = response.json()[0]
        self.assertEqual(row['sku'], 'SKU-001')
        self.assertEqual(row['name'], 'Rice')
        self.assertEqual(row['category'], 'Groceries')
        self.assertEqual(row['barcode'], '480000000001')
        self.assertEqual(row['cost'], '75.0000')
        self.assertEqual(row['retail_price'], '85.50')
        self.assertEqual(row['wholesale_min_qty'], '25.000')
        self.assertEqual(row['wholesale_price'], '80.00')
        self.assertEqual(row['case_name'], 'sack')
        self.assertEqual(row['case_factor'], '25.000')
        self.assertEqual(row['case_retail_price'], '2000.00')
        self.assertEqual(row['discount_type'], 'none')
        self.assertEqual(row['vat_status'], 'vatable')

    def test_owner_can_create_category_and_duplicate_is_rejected(self):
        self.client.force_login(self.owner)
        first = self.client.post(
            '/api/v1/categories',
            data={'name': 'Drinks'},
            content_type='application/json',
        )
        duplicate = self.client.post(
            '/api/v1/categories',
            data={'name': 'drinks'},
            content_type='application/json',
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(duplicate.status_code, 409)

    def test_product_editor_can_create_product_but_cross_business_category_is_blocked(self):
        other_category = Category.objects.create(
            business=self.other_business,
            name='Other',
        )
        self.client.force_login(self.manager)
        response = self.client.post(
            '/api/v1/products',
            data={
                'sku': 'SKU-001',
                'name': 'Rice',
                'name_fil': 'Bigas',
                'category_id': str(other_category.id),
                'base_unit': 'kg',
                'sold_by_weight': True,
                'vat_status': 'vatable',
                'discount_type': 'none',
                'is_active': True,
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 404)

    def test_cashier_cannot_create_or_edit_products(self):
        product = self.create_product()
        self.client.force_login(self.cashier)
        create = self.client.post(
            '/api/v1/products',
            data={
                'sku': 'SKU-002',
                'name': 'Sugar',
                'category_id': str(self.category.id),
                'base_unit': 'pc',
            },
            content_type='application/json',
        )
        update = self.client.patch(
            f'/api/v1/products/{product.id}',
            data={
                'sku': 'SKU-001',
                'name': 'Changed Rice',
                'category_id': str(self.category.id),
                'base_unit': 'kg',
                'sold_by_weight': True,
                'vat_status': 'vatable',
                'discount_type': 'none',
                'is_active': True,
            },
            content_type='application/json',
        )
        self.assertEqual(create.status_code, 403)
        self.assertEqual(update.status_code, 403)

    def test_stock_clerk_cannot_configure_product_discounts(self):
        product = self.create_product()
        product.discount_type = Product.DISCOUNT_STATUTORY_20
        product.save(update_fields=['discount_type'])
        stock_clerk = User.objects.create_user(
            employee_number='STOCK-001',
            business=self.business,
            pin='123456',
            full_name='Stock Clerk',
            role=User.ROLE_STOCK_CLERK,
        )
        self.client.force_login(stock_clerk)

        update = self.client.patch(
            f'/api/v1/products/{product.id}',
            data={
                'sku': product.sku,
                'name': product.name,
                'category_id': str(self.category.id),
                'base_unit': product.base_unit,
                'sold_by_weight': True,
                'vat_status': product.vat_status,
                'discount_type': 'none',
                'is_active': True,
            },
            content_type='application/json',
        )
        create = self.client.post(
            '/api/v1/products',
            data={
                'sku': 'SKU-002',
                'name': 'Sugar',
                'category_id': str(self.category.id),
                'base_unit': 'pc',
                'discount_type': Product.DISCOUNT_STATUTORY_20,
            },
            content_type='application/json',
        )

        self.assertEqual(update.status_code, 403)
        self.assertEqual(create.status_code, 403)
        product.refresh_from_db()
        self.assertEqual(product.discount_type, Product.DISCOUNT_STATUTORY_20)

    def test_base_unit_and_barcode_are_created_for_own_business(self):
        product = self.create_product()
        self.client.force_login(self.manager)
        unit_response = self.client.post(
            f'/api/v1/products/{product.id}/units',
            data={'name': 'kg', 'factor': '1', 'is_base': True},
            content_type='application/json',
        )
        self.assertEqual(unit_response.status_code, 200)
        unit = ProductUnit.objects.get(id=unit_response.json()['id'])
        barcode_response = self.client.post(
            f'/api/v1/units/{unit.id}/barcodes',
            data={'code': '000123'},
            content_type='application/json',
        )
        self.assertEqual(barcode_response.status_code, 200)
        barcode = Barcode.objects.get(code='000123')
        self.assertEqual(barcode.business, self.business)

    def test_duplicate_barcode_is_rejected(self):
        product = self.create_product()
        unit = ProductUnit.objects.create(
            business=self.business,
            product=product,
            name='kg',
            factor='1',
            is_base=True,
        )
        Barcode.objects.create(
            business=self.business,
            product_unit=unit,
            code='000123',
        )
        self.client.force_login(self.manager)
        response = self.client.post(
            f'/api/v1/units/{unit.id}/barcodes',
            data={'code': '000123'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 409)

    def test_authorized_user_can_add_price_and_unauthorized_user_cannot(self):
        product = self.create_product()
        unit = ProductUnit.objects.create(
            business=self.business,
            product=product,
            name='kg',
            factor='1',
            is_base=True,
        )
        self.cashier.can_change_prices = False
        self.cashier.save(update_fields=['can_change_prices'])
        payload = {
            'tier': 'retail',
            'min_qty': '1',
            'amount': '85.50',
            'branch_id': str(self.branch.id),
        }

        self.client.force_login(self.cashier)
        rejected = self.client.post(
            f'/api/v1/units/{unit.id}/prices',
            data=payload,
            content_type='application/json',
        )

        self.client.force_login(self.owner)
        accepted = self.client.post(
            f'/api/v1/units/{unit.id}/prices',
            data=payload,
            content_type='application/json',
        )
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(accepted.status_code, 200)
        price = Price.objects.get(amount='85.50')
        self.assertEqual(price.created_by, self.owner)

    def test_wholesale_price_requires_minimum_quantity_25(self):
        product = self.create_product()
        unit = ProductUnit.objects.create(
            business=self.business,
            product=product,
            name='kg',
            factor='1',
            is_base=True,
        )
        self.client.force_login(self.owner)

        response = self.client.post(
            f'/api/v1/units/{unit.id}/prices',
            data={
                'tier': 'wholesale',
                'min_qty': '24',
                'amount': '80.00',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Price.objects.filter(product_unit=unit).exists())

    def test_barcode_lookup_is_scoped_to_business(self):
        product = self.create_product()
        unit = ProductUnit.objects.create(
            business=self.business,
            product=product,
            name='kg',
            factor='1',
            is_base=True,
        )
        Barcode.objects.create(
            business=self.business,
            product_unit=unit,
            code='000123',
        )
        other_product = Product.objects.create(
            business=self.other_business,
            sku='OTHER-001',
            name='Other',
            category=Category.objects.create(
                business=self.other_business,
                name='Other',
            ),
            base_unit='pc',
        )
        other_unit = ProductUnit.objects.create(
            business=self.other_business,
            product=other_product,
            name='pc',
            factor='1',
            is_base=True,
        )
        Barcode.objects.create(
            business=self.other_business,
            product_unit=other_unit,
            code='999',
        )

        self.client.force_login(self.owner)
        found = self.client.get('/api/v1/barcodes/000123')
        missing = self.client.get('/api/v1/barcodes/999')
        self.assertEqual(found.status_code, 200)
        self.assertEqual(found.json()['product_sku'], 'SKU-001')
        self.assertEqual(missing.status_code, 404)

    def test_product_import_preview_validates_rows_without_saving(self):
        csv_file = SimpleUploadedFile(
            'products.csv',
            (
                b'sku,name,category,base_unit,retail_price,name_fil,barcode,cost,'
                b'wholesale_min_qty,wholesale_price,case_name,case_factor,case_retail_price\n'
                b'SKU-100,Rice,Groceries,kg,85.50,Bigas,000123,70.00,25,82.50,Case,10,800.00\n'
            ),
            content_type='text/csv',
        )
        self.client.force_login(self.owner)

        response = self.client.post(
            '/api/v1/imports/products/preview',
            data={'file': csv_file},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['valid'])
        self.assertEqual(response.json()['rows'][0]['sku'], 'SKU-100')
        self.assertFalse(Product.objects.filter(sku='SKU-100').exists())

    def test_product_import_preview_reports_existing_sku_and_bad_wholesale_pair(self):
        self.create_product(sku='SKU-100')
        csv_file = SimpleUploadedFile(
            'products.csv',
            (
                b'sku,name,category,base_unit,retail_price,wholesale_min_qty,wholesale_price\n'
                b'SKU-100,Rice,Groceries,kg,85.50,10,\n'
            ),
            content_type='text/csv',
        )
        self.client.force_login(self.owner)

        response = self.client.post(
            '/api/v1/imports/products/preview',
            data={'file': csv_file},
        )

        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(body['valid'])
        self.assertTrue(any('already exists' in error for error in body['errors']))
        self.assertTrue(any('must be used together' in error for error in body['errors']))

    def test_product_import_rejects_wholesale_minimum_other_than_25(self):
        csv_file = SimpleUploadedFile(
            'products.csv',
            (
                b'sku,name,category,base_unit,retail_price,wholesale_min_qty,wholesale_price\n'
                b'SKU-100,Rice,Groceries,kg,85.50,24,80.00\n'
            ),
            content_type='text/csv',
        )
        self.client.force_login(self.owner)

        response = self.client.post(
            '/api/v1/imports/products/preview',
            data={'file': csv_file},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['valid'])
        self.assertTrue(
            any('wholesale_min_qty must be 25' in error for error in response.json()['errors'])
        )

    def test_product_import_commit_creates_all_related_records(self):
        self.client.force_login(self.owner)
        preview_row = {
            'row_number': 2,
            'sku': 'SKU-100',
            'name': 'Rice',
            'name_fil': 'Bigas',
            'category': 'Groceries',
            'base_unit': 'kg',
            'barcode': '000123',
            'cost': '70.0000',
            'retail_price': '85.50',
            'wholesale_min_qty': '25',
            'wholesale_price': '82.50',
            'case_name': 'Case',
            'case_factor': '10',
            'case_retail_price': '800.00',
            'discount_type': 'none',
            'vat_status': 'vatable',
        }

        response = self.client.post(
            '/api/v1/imports/products/commit',
            data={'rows': [preview_row]},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['imported'], 1)
        product = Product.objects.get(sku='SKU-100')
        self.assertEqual(product.units.count(), 2)
        self.assertEqual(Barcode.objects.filter(code='000123').count(), 1)
        self.assertEqual(Price.objects.filter(product_unit__product=product).count(), 3)

    def test_bad_product_import_commit_saves_nothing(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            '/api/v1/imports/products/commit',
            data={
                'rows': [
                    {
                        'row_number': 2,
                        'sku': 'SKU-100',
                        'name': 'Rice',
                        'category': 'Groceries',
                        'base_unit': 'kg',
                        'retail_price': '-1',
                    },
                    {
                        'row_number': 3,
                        'sku': 'SKU-101',
                        'name': 'Sugar',
                        'category': 'Groceries',
                        'base_unit': 'pc',
                        'retail_price': '50',
                    },
                ]
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Product.objects.filter(sku__in=['SKU-100', 'SKU-101']).exists())

    def test_only_owner_can_import_products(self):
        self.client.force_login(self.manager)
        csv_file = SimpleUploadedFile(
            'products.csv',
            b'sku,name,category,base_unit,retail_price\nSKU-100,Rice,Groceries,kg,85.50\n',
            content_type='text/csv',
        )
        response = self.client.post(
            '/api/v1/imports/products/preview',
            data={'file': csv_file},
        )
        self.assertEqual(response.status_code, 403)


class CheckoutCoreAPITests(TestCase):
    def setUp(self):
        self.client = Client()
        self.business = Business.objects.create(code='STORE-A', name='Store A')
        self.other_business = Business.objects.create(code='STORE-B', name='Store B')
        self.owner = User.objects.create_user(
            employee_number='OWNER',
            business=self.business,
            pin='123456',
            full_name='Owner',
            role=User.ROLE_OWNER,
        )
        self.cashier = User.objects.create_user(
            employee_number='CASH-001',
            business=self.business,
            pin='123456',
            full_name='Cashier',
            role=User.ROLE_CASHIER,
        )
        self.branch = Branch.objects.create(
            business=self.business,
            code='MAIN',
            name='Main',
            is_main=True,
        )
        self.other_branch = Branch.objects.create(
            business=self.business,
            code='NORTH',
            name='North',
        )
        UserBranch.objects.create(
            business=self.business,
            user=self.cashier,
            branch=self.branch,
        )
        self.category = Category.objects.create(
            business=self.business,
            name='Groceries',
        )
        self.product = Product.objects.create(
            business=self.business,
            sku='RICE-001',
            name='Rice',
            category=self.category,
            base_unit='kg',
            sold_by_weight=True,
        )
        self.unit = ProductUnit.objects.create(
            business=self.business,
            product=self.product,
            name='kg',
            factor='1',
            is_base=True,
        )

    def add_price(self, tier, amount, min_qty, branch=None, effective_from=None):
        return Price.objects.create(
            business=self.business,
            product_unit=self.unit,
            branch=branch,
            tier=tier,
            min_qty=min_qty,
            amount=amount,
            effective_from=effective_from or timezone.now() - timedelta(days=1),
            created_by=self.owner,
        )

    def record_opening_stock(
        self,
        quantity,
        branch=None,
        product=None,
    ):
        self.client.force_login(self.owner)
        response = self.client.post(
            '/api/v1/inventory/movements',
            data={
                'branch_id': str((branch or self.branch).id),
                'product_id': str((product or self.product).id),
                'movement_type': 'opening',
                'quantity_delta': str(quantity),
                'reason': 'Opening stock',
                'request_id': str(uuid4()),
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response

    def test_quote_selects_retail_below_25_and_wholesale_at_25(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.add_price(Price.WHOLESALE, '45.00', '25')
        self.client.force_login(self.cashier)

        retail_response = self.client.post(
            '/api/v1/checkout/quote',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '24'}],
            },
            content_type='application/json',
        )
        wholesale_response = self.client.post(
            '/api/v1/checkout/quote',
            data={
                'branch_id': str(self.branch.id),
                'items': [
                    {'product_unit_id': str(self.unit.id), 'quantity': '12'},
                    {'product_unit_id': str(self.unit.id), 'quantity': '13'},
                ],
            },
            content_type='application/json',
        )

        self.assertEqual(retail_response.status_code, 200)
        self.assertEqual(retail_response.json()['lines'][0]['price_tier'], 'retail')
        self.assertEqual(retail_response.json()['total'], '1200.00')
        self.assertEqual(wholesale_response.status_code, 200)
        self.assertEqual(wholesale_response.json()['lines'][0]['quantity'], '25')
        self.assertEqual(wholesale_response.json()['lines'][0]['price_tier'], 'wholesale')
        self.assertEqual(wholesale_response.json()['total'], '1125.00')

    def test_quote_ignores_wholesale_rows_below_confirmed_minimum(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.add_price(Price.WHOLESALE, '1.00', '1')
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/checkout/quote',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '25'}],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['lines'][0]['price_tier'], 'retail')
        self.assertEqual(response.json()['total'], '1250.00')

    def test_quote_uses_branch_override_and_ignores_future_prices(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.add_price(Price.RETAIL, '40.00', '1', branch=self.branch)
        self.add_price(
            Price.RETAIL,
            '1.00',
            '1',
            branch=self.branch,
            effective_from=timezone.now() + timedelta(days=1),
        )
        self.client.force_login(self.owner)

        response = self.client.post(
            '/api/v1/checkout/quote',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '1.250'}],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['lines'][0]['unit_price'], '40.00')
        self.assertEqual(response.json()['total'], '50.00')

    def test_quote_requires_branch_assignment_for_cashier(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/checkout/quote',
            data={
                'branch_id': str(self.other_branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '1'}],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)

    def test_quote_cannot_access_another_business_product(self):
        other_category = Category.objects.create(
            business=self.other_business,
            name='Other',
        )
        other_product = Product.objects.create(
            business=self.other_business,
            sku='OTHER-001',
            name='Other',
            category=other_category,
            base_unit='pc',
        )
        other_unit = ProductUnit.objects.create(
            business=self.other_business,
            product=other_product,
            name='pc',
            factor='1',
            is_base=True,
        )
        mismatched_unit = ProductUnit.objects.create(
            business=self.business,
            product=other_product,
            name='mismatched',
            factor='1',
            is_base=False,
        )
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/checkout/quote',
            data={
                'branch_id': str(self.branch.id),
                'items': [
                    {'product_unit_id': str(other_unit.id), 'quantity': '1'},
                ],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 404)
        mismatched_response = self.client.post(
            '/api/v1/checkout/quote',
            data={
                'branch_id': str(self.branch.id),
                'items': [
                    {'product_unit_id': str(mismatched_unit.id), 'quantity': '1'},
                ],
            },
            content_type='application/json',
        )
        self.assertEqual(mismatched_response.status_code, 404)

    def test_quote_requires_effective_price(self):
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/checkout/quote',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '1'}],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_cash_sale_persists_price_snapshots_and_computes_change(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('10')
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/sales/',
            data={
                'branch_id': str(self.branch.id),
                'items': [
                    {'product_unit_id': str(self.unit.id), 'quantity': '1.500'},
                ],
                'cash_received': '100.00',
                'request_id': 'ec13d88c-304d-4617-962c-7c0684e69a0a',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        sale = Sale.objects.get(id=response.json()['id'])
        line = sale.items.get()
        self.assertEqual(sale.cashier, self.cashier)
        self.assertEqual(sale.branch, self.branch)
        self.assertEqual(sale.total, Decimal('75.00'))
        self.assertEqual(sale.cash_received, Decimal('100.00'))
        self.assertEqual(sale.change_due, Decimal('25.00'))
        self.assertEqual(line.quantity, Decimal('1.500'))
        self.assertEqual(line.base_unit, 'kg')
        self.assertEqual(line.unit_factor, Decimal('1.000'))
        self.assertEqual(line.unit_price, Decimal('50.00'))
        self.assertEqual(line.line_total, Decimal('75.00'))
        self.assertEqual(line.product_name, 'Rice')
        balance = InventoryBalance.objects.get(
            branch=self.branch,
            product=self.product,
        )
        self.assertEqual(balance.on_hand, Decimal('8.500000'))
        movement = InventoryMovement.objects.get(
            sale_line=line,
            movement_type=InventoryMovement.SALE,
        )
        self.assertEqual(movement.quantity_delta, Decimal('-1.500000'))

        self.product.name = 'Rice renamed'
        self.product.save(update_fields=['name'])
        detail = self.client.get(f'/api/v1/sales/{sale.id}')
        self.assertEqual(detail.status_code, 200, detail.content)
        self.assertEqual(detail.json()['items'][0]['product_name'], 'Rice')

        listing = self.client.get('/api/v1/sales')
        self.assertEqual(listing.status_code, 200, listing.content)
        self.assertEqual(listing.json()[0]['receipt_number'], str(sale.request_id))

    def test_cash_sale_deducts_stock_using_snapshotted_unit_factor(self):
        case_unit = ProductUnit.objects.create(
            business=self.business,
            product=self.product,
            name='sack',
            factor='25',
            is_base=False,
        )
        Price.objects.create(
            business=self.business,
            product_unit=case_unit,
            tier=Price.RETAIL,
            min_qty='1',
            amount='50.00',
            effective_from=timezone.now() - timedelta(days=1),
            created_by=self.owner,
        )
        self.record_opening_stock('100')
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/sales/',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(case_unit.id), 'quantity': '2'}],
                'cash_received': '100.00',
                'request_id': 'e389fc20-5f23-4f25-8708-dd5d55854f8d',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        line = Sale.objects.get(id=response.json()['id']).items.get()
        self.assertEqual(line.unit_factor, Decimal('25.000'))
        self.assertEqual(line.base_unit, 'kg')
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('50.000000'),
        )
        self.assertEqual(
            line.inventory_movement.quantity_delta,
            Decimal('-50.000000'),
        )

    def test_cash_sale_with_insufficient_stock_is_rolled_back(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('1')
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/sales/',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '2'}],
                'cash_received': '100.00',
                'request_id': '4f39db19-1085-45da-8ec6-6586a506858d',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 409)
        self.assertFalse(Sale.objects.exists())
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('1.000000'),
        )
        self.assertFalse(
            InventoryMovement.objects.filter(
                movement_type=InventoryMovement.SALE,
            ).exists()
        )

    def test_cash_sale_is_blocked_when_branch_has_no_opening_stock(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/sales/',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '1'}],
                'cash_received': '50.00',
                'request_id': 'f653434e-df1d-40f3-b5a3-4f85c40fd96c',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 409)
        self.assertFalse(Sale.objects.exists())

    def test_cash_sale_aggregates_items_and_retry_does_not_duplicate_sale(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.add_price(Price.WHOLESALE, '45.00', '25')
        self.record_opening_stock('30')
        self.client.force_login(self.cashier)
        payload = {
            'branch_id': str(self.branch.id),
            'items': [
                {'product_unit_id': str(self.unit.id), 'quantity': '12'},
                {'product_unit_id': str(self.unit.id), 'quantity': '13'},
            ],
            'cash_received': '1200.00',
            'request_id': '22c82287-bf70-4afd-b7d7-476cde432d70',
        }

        first = self.client.post(
            '/api/v1/sales/',
            data=payload,
            content_type='application/json',
        )
        retry = self.client.post(
            '/api/v1/sales/',
            data=payload,
            content_type='application/json',
        )

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(first.json()['id'], retry.json()['id'])
        self.assertEqual(first.json()['total'], '1125.00')
        self.assertEqual(first.json()['change_due'], '75.00')
        self.assertEqual(len(first.json()['items']), 1)
        self.assertEqual(first.json()['items'][0]['quantity'], '25.000')
        self.assertEqual(first.json()['items'][0]['price_tier'], 'wholesale')
        self.assertEqual(Sale.objects.count(), 1)
        self.assertEqual(Sale.objects.get().items.count(), 1)
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('5.000000'),
        )
        self.assertEqual(
            InventoryMovement.objects.filter(
                movement_type=InventoryMovement.SALE,
            ).count(),
            1,
        )

    def test_cash_sale_rejects_insufficient_cash_and_reused_request_payload(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('10')
        self.client.force_login(self.cashier)
        payload = {
            'branch_id': str(self.branch.id),
            'items': [{'product_unit_id': str(self.unit.id), 'quantity': '2'}],
            'cash_received': '99.99',
            'request_id': 'd289dc08-b5be-47f0-bca5-5472b1d0e35a',
        }

        insufficient = self.client.post(
            '/api/v1/sales/',
            data=payload,
            content_type='application/json',
        )
        self.assertEqual(insufficient.status_code, 400)
        self.assertFalse(Sale.objects.exists())

        payload['cash_received'] = '100.00'
        created = self.client.post(
            '/api/v1/sales/',
            data=payload,
            content_type='application/json',
        )
        payload['cash_received'] = '101.00'
        conflict = self.client.post(
            '/api/v1/sales/',
            data=payload,
            content_type='application/json',
        )

        self.assertEqual(created.status_code, 200, created.content)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(Sale.objects.count(), 1)
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('8.000000'),
        )

    def test_cash_sale_requires_assigned_branch_and_cannot_sell_other_business_unit(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('10')
        self.client.force_login(self.cashier)
        payload = {
            'branch_id': str(self.other_branch.id),
            'items': [{'product_unit_id': str(self.unit.id), 'quantity': '1'}],
            'cash_received': '50.00',
            'request_id': 'ddee178f-77f6-484e-91fd-9a7cd26362c1',
        }

        wrong_branch = self.client.post(
            '/api/v1/sales/',
            data=payload,
            content_type='application/json',
        )
        self.assertEqual(wrong_branch.status_code, 403)

        other_category = Category.objects.create(
            business=self.other_business,
            name='Other',
        )
        other_product = Product.objects.create(
            business=self.other_business,
            sku='OTHER-001',
            name='Other',
            category=other_category,
            base_unit='pc',
        )
        other_unit = ProductUnit.objects.create(
            business=self.other_business,
            product=other_product,
            name='pc',
            factor='1',
            is_base=True,
        )
        payload['branch_id'] = str(self.branch.id)
        payload['items'] = [
            {'product_unit_id': str(other_unit.id), 'quantity': '1'},
        ]
        wrong_business = self.client.post(
            '/api/v1/sales/',
            data=payload,
            content_type='application/json',
        )
        self.assertEqual(wrong_business.status_code, 404)
        self.assertFalse(Sale.objects.exists())

    def test_owner_can_sell_at_any_active_branch_and_sales_are_business_scoped(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('10', branch=self.other_branch)
        self.client.force_login(self.owner)

        response = self.client.post(
            '/api/v1/sales/',
            data={
                'branch_id': str(self.other_branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '1'}],
                'cash_received': '50.00',
                'request_id': '1936fdb0-74e0-448f-8046-ff96a8c231ca',
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)

        other_owner = User.objects.create_user(
            employee_number='OWNER-B',
            business=self.other_business,
            pin='123456',
            full_name='Other Owner',
            role=User.ROLE_OWNER,
        )
        self.client.force_login(other_owner)
        detail = self.client.get(f"/api/v1/sales/{response.json()['id']}")

        self.assertEqual(detail.status_code, 404)

    def test_split_tenders_record_e_wallet_reference_and_internal_receipt(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('10')
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/sales/',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '2'}],
                'payments': [
                    {'method': 'cash', 'amount': '50.00'},
                    {
                        'method': 'e_wallet',
                        'amount': '60.00',
                        'reference': 'EW-REF-001',
                    },
                ],
                'request_id': 'e03e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        sale = Sale.objects.get(id=response.json()['id'])
        self.assertEqual(sale.total, Decimal('100.00'))
        self.assertEqual(sale.cash_received, Decimal('50.00'))
        self.assertEqual(sale.change_due, Decimal('10.00'))
        self.assertEqual(
            list(sale.payments.order_by('method').values_list(
                'method',
                'amount',
                'reference',
            )),
            [
                ('cash', Decimal('50.00'), ''),
                ('e_wallet', Decimal('60.00'), 'EW-REF-001'),
            ],
        )

        receipt = self.client.get(f'/api/v1/sales/{sale.id}/receipt')
        self.assertEqual(receipt.status_code, 200, receipt.content)
        self.assertEqual(receipt.json()['receipt_number'], str(sale.request_id))
        self.assertEqual(
            receipt.json()['document_notice'],
            'INTERNAL SALE RECEIPT - NOT A BIR TAX INVOICE',
        )
        self.assertEqual(receipt.json()['change_due'], '10.00')

    def test_named_ewallet_and_card_tenders_are_saved(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('5')
        self.client.force_login(self.cashier)

        for index, (method, reference) in enumerate((
            ('gcash', 'GC-REF-001'),
            ('maya', 'MY-REF-001'),
            ('card', ''),
        )):
            response = self.client.post(
                '/api/v1/sales/',
                data={
                    'branch_id': str(self.branch.id),
                    'items': [{
                        'product_unit_id': str(self.unit.id),
                        'quantity': '1',
                    }],
                    'payments': [{
                        'method': method,
                        'amount': '50.00',
                        'reference': reference,
                    }],
                    'request_id': (
                        f'9b58dc1d-cc14-4ed2-a551-00000000000{index}'
                    ),
                },
                content_type='application/json',
            )

            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()['payments'][0]['method'], method)
            self.assertEqual(response.json()['payments'][0]['reference'], reference)

    def test_bnpc_discount_enforces_the_weekly_spend_and_discount_caps(self):
        self.product.discount_type = Product.DISCOUNT_BNPC_5
        self.product.save(update_fields=['discount_type'])
        self.add_price(Price.RETAIL, '1000.00', '1')
        self.record_opening_stock('10')
        self.client.force_login(self.cashier)

        def purchase(quantity, cash_received, request_id):
            return self.client.post(
                '/api/v1/sales/',
                data={
                    'branch_id': str(self.branch.id),
                    'items': [
                        {
                            'product_unit_id': str(self.unit.id),
                            'quantity': str(quantity),
                        },
                    ],
                    'cash_received': str(cash_received),
                    'discount_beneficiary_type': 'senior',
                    'discount_beneficiary_id': 'SC-1234-567',
                    'request_id': request_id,
                },
                content_type='application/json',
            )

        first = purchase(2, '1900.00', '213e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b')
        second = purchase(1, '975.00', '313e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b')
        third = purchase(1, '1000.00', '413e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b')

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(second.status_code, 200, second.content)
        self.assertEqual(third.status_code, 200, third.content)
        self.assertEqual(first.json()['discount_total'], '100.00')
        self.assertEqual(second.json()['discount_total'], '25.00')
        self.assertEqual(third.json()['discount_total'], '0.00')
        sale = Sale.objects.get(id=first.json()['id'])
        self.assertEqual(sale.discount_beneficiary_last4, '4567')
        self.assertNotIn(
            '1234567',
            sale.discount_beneficiary_key,
        )
        usage = DiscountUsage.objects.get(
            business=self.business,
            beneficiary_key=sale.discount_beneficiary_key,
        )
        self.assertEqual(usage.eligible_spend, Decimal('2500.00'))
        self.assertEqual(usage.discount_amount, Decimal('125.00'))

    def test_statutory_twenty_percent_discount_is_snapshotted_per_line(self):
        self.product.discount_type = Product.DISCOUNT_STATUTORY_20
        self.product.save(update_fields=['discount_type'])
        self.add_price(Price.RETAIL, '100.00', '1')
        self.record_opening_stock('2')
        self.client.force_login(self.cashier)

        response = self.client.post(
            '/api/v1/sales/',
            data={
                'branch_id': str(self.branch.id),
                'items': [{'product_unit_id': str(self.unit.id), 'quantity': '1'}],
                'payments': [
                    {'method': 'cash', 'amount': '80.00'},
                ],
                'discount_beneficiary_type': 'pwd',
                'discount_beneficiary_id': 'PWD-00998877',
                'request_id': '513e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        line = Sale.objects.get(id=response.json()['id']).items.get()
        self.assertEqual(line.gross_line_total, Decimal('100.00'))
        self.assertEqual(line.discount_type, Product.DISCOUNT_STATUTORY_20)
        self.assertEqual(line.discount_amount, Decimal('20.00'))
        self.assertEqual(line.line_total, Decimal('80.00'))

    def test_offline_sync_uses_signed_catalog_and_flags_oversell_idempotently(self):
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('1')
        self.client.force_login(self.cashier)
        catalog_response = self.client.get(
            f'/api/v1/checkout/offline-catalog?branch_id={self.branch.id}'
        )
        self.assertEqual(catalog_response.status_code, 200, catalog_response.content)
        catalog = catalog_response.json()
        payload = {
            'branch_id': str(self.branch.id),
            'items': [{'product_unit_id': str(self.unit.id), 'quantity': '2'}],
            'payments': [{'method': 'cash', 'amount': '100.00'}],
            'request_id': '613e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b',
            'sold_at': catalog['catalog']['issued_at'],
            'catalog_token': catalog['token'],
        }

        first = self.client.post(
            '/api/v1/sales/sync',
            data=payload,
            content_type='application/json',
        )
        retry = self.client.post(
            '/api/v1/sales/sync',
            data=payload,
            content_type='application/json',
        )

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(first.json()['id'], retry.json()['id'])
        self.assertTrue(first.json()['is_offline'])
        self.assertTrue(first.json()['oversold'])
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('-1.000000'),
        )
        self.assertEqual(
            InventoryMovement.objects.filter(
                movement_type=InventoryMovement.SALE,
            ).count(),
            1,
        )

    def test_offline_sync_rejects_tampered_catalog_and_weekly_capped_discount(self):
        self.product.discount_type = Product.DISCOUNT_BNPC_5
        self.product.save(update_fields=['discount_type'])
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('10')
        self.client.force_login(self.cashier)
        catalog_response = self.client.get(
            f'/api/v1/checkout/offline-catalog?branch_id={self.branch.id}'
        )
        self.assertEqual(catalog_response.status_code, 200, catalog_response.content)
        catalog = catalog_response.json()
        common_payload = {
            'branch_id': str(self.branch.id),
            'items': [{'product_unit_id': str(self.unit.id), 'quantity': '1'}],
            'payments': [{'method': 'cash', 'amount': '50.00'}],
            'sold_at': catalog['catalog']['issued_at'],
        }
        tampered = self.client.post(
            '/api/v1/sales/sync',
            data={
                **common_payload,
                'request_id': '713e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b',
                'catalog_token': f"{catalog['token']}x",
            },
            content_type='application/json',
        )
        capped_discount = self.client.post(
            '/api/v1/sales/sync',
            data={
                **common_payload,
                'payments': [{'method': 'cash', 'amount': '47.50'}],
                'discount_beneficiary_type': 'senior',
                'discount_beneficiary_id': 'SC-1234-567',
                'request_id': '813e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b',
                'catalog_token': catalog['token'],
            },
            content_type='application/json',
        )

        self.assertEqual(tampered.status_code, 400)
        self.assertEqual(capped_discount.status_code, 409)
        self.assertFalse(Sale.objects.exists())

    def test_offline_sync_applies_catalogued_statutory_discount(self):
        self.product.discount_type = Product.DISCOUNT_STATUTORY_20
        self.product.save(update_fields=['discount_type'])
        self.add_price(Price.RETAIL, '50.00', '1')
        self.record_opening_stock('10')
        self.client.force_login(self.cashier)
        catalog_response = self.client.get(
            f'/api/v1/checkout/offline-catalog?branch_id={self.branch.id}'
        )
        self.assertEqual(catalog_response.status_code, 200, catalog_response.content)
        catalog = catalog_response.json()
        self.assertEqual(
            catalog['catalog']['discount_policy']['statutory_20']['rate'],
            '0.20',
        )
        self.assertTrue(
            catalog['catalog']['discount_policy']['statutory_20']['offline_allowed']
        )

        response = self.client.post(
            '/api/v1/sales/sync',
            data={
                'branch_id': str(self.branch.id),
                'items': [{
                    'product_unit_id': str(self.unit.id),
                    'quantity': '1',
                }],
                'payments': [{'method': 'cash', 'amount': '40.00'}],
                'discount_beneficiary_type': 'pwd',
                'discount_beneficiary_id': 'PWD-1234-567',
                'request_id': '913e8c1d-c6d3-4f2e-8ca0-cf57551d0f0b',
                'sold_at': catalog['catalog']['issued_at'],
                'catalog_token': catalog['token'],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['total'], '40.00')
        sale = Sale.objects.get(id=response.json()['id'])
        self.assertTrue(sale.is_offline)
        self.assertEqual(sale.discount_beneficiary_last4, '4567')
        self.assertFalse(DiscountUsage.objects.exists())

    def test_utang_policy_helpers_apply_confirmed_threshold_and_growth(self):
        self.assertFalse(has_paid_required_utang(Decimal('1000'), Decimal('749.99')))
        self.assertTrue(has_paid_required_utang(Decimal('1000'), Decimal('750')))
        self.assertTrue(has_paid_required_utang(Decimal('0'), Decimal('0')))
        self.assertEqual(
            increased_utang_limit(Decimal('20000'), loan_repaid_on_time=True),
            Decimal('23000.00'),
        )
        self.assertEqual(
            increased_utang_limit(Decimal('20000'), loan_repaid_on_time=False),
            Decimal('20000'),
        )
        self.assertEqual(
            increased_utang_limit(
                increased_utang_limit(Decimal('20000'), loan_repaid_on_time=True),
                loan_repaid_on_time=True,
            ),
            Decimal('26450.00'),
        )
        with self.assertRaises(ValueError):
            has_paid_required_utang(Decimal('-1'), Decimal('0'))

    def test_utang_policy_endpoint_exposes_approved_limits(self):
        self.client.force_login(self.owner)

        response = self.client.get('/api/v1/checkout/utang-policy')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['initial_limit'], '20000.00')
        self.assertEqual(
            response.json()['repayment_fraction_before_new_utang'],
            '0.75',
        )
        self.assertEqual(
            response.json()['limit_increase_after_on_time_full_repayment'],
            '0.15',
        )
        self.assertEqual(
            response.json()['repayment_options'],
            ['one_month_full_payment', 'four_weekly_installments'],
        )

# Create your tests here.
