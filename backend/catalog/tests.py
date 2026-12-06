from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.models import User, UserBranch
from catalog.models import Barcode, Category, Price, Product, ProductUnit
from organizations.models import Branch, Business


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
                b'SKU-100,Rice,Groceries,kg,85.50,Bigas,000123,70.00,10,82.50,Case,10,800.00\n'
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
            'wholesale_min_qty': '10',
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

# Create your tests here.
