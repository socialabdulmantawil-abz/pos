from decimal import Decimal
from uuid import uuid4

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class SalePaymentDataMigrationTests(TransactionTestCase):
    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        supporting_app_leaves = [
            node
            for node in executor.loader.graph.leaf_nodes()
            if node[0] in {'accounts', 'catalog', 'organizations'}
        ]
        self.migrate_from = supporting_app_leaves + [
            ('sales', '0002_unit_base_snapshots'),
        ]
        self.migrate_to = supporting_app_leaves + [
            ('sales', '0003_discountusage_salepayment_and_more'),
        ]
        executor.migrate(self.migrate_from)
        old_apps = executor.loader.project_state(self.migrate_from).apps

        business_model = old_apps.get_model('organizations', 'Business')
        branch_model = old_apps.get_model('organizations', 'Branch')
        user_model = old_apps.get_model('accounts', 'User')
        category_model = old_apps.get_model('catalog', 'Category')
        product_model = old_apps.get_model('catalog', 'Product')
        product_unit_model = old_apps.get_model('catalog', 'ProductUnit')
        sale_model = old_apps.get_model('sales', 'Sale')
        sale_line_model = old_apps.get_model('sales', 'SaleLine')

        business = business_model.objects.create(
            code='MIGRATION-STORE',
            name='Migration Store',
        )
        branch = branch_model.objects.create(
            business_id=business.id,
            code='MAIN',
            name='Main',
            is_main=True,
        )
        cashier = user_model.objects.create(
            business_id=business.id,
            employee_number='CASH-001',
            full_name='Cashier',
            role='cashier',
            password='test-hash',
        )
        category = category_model.objects.create(
            business_id=business.id,
            name='Groceries',
        )
        product = product_model.objects.create(
            business_id=business.id,
            category_id=category.id,
            sku='SKU-001',
            name='Rice',
            base_unit='kg',
        )
        unit = product_unit_model.objects.create(
            business_id=business.id,
            product_id=product.id,
            name='kg',
            factor=Decimal('1.000'),
            is_base=True,
        )
        sale = sale_model.objects.create(
            business_id=business.id,
            branch_id=branch.id,
            cashier_id=cashier.id,
            request_id=uuid4(),
            sold_at=timezone.now(),
            total=Decimal('30.00'),
            cash_received=Decimal('40.00'),
            change_due=Decimal('10.00'),
        )
        sale_line_model.objects.create(
            business_id=business.id,
            sale_id=sale.id,
            product_unit_id=unit.id,
            line_number=1,
            sku='SKU-001',
            product_name='Rice',
            unit_name='kg',
            base_unit='kg',
            unit_factor=Decimal('1.000'),
            quantity=Decimal('1.000'),
            price_tier='retail',
            unit_price=Decimal('30.00'),
            line_total=Decimal('30.00'),
        )
        self.sale_id = sale.id

        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        new_apps = executor.loader.project_state(self.migrate_to).apps
        self.migrated_sale = new_apps.get_model('sales', 'Sale').objects.get(
            id=self.sale_id
        )
        self.migrated_line = new_apps.get_model('sales', 'SaleLine').objects.get(
            sale_id=self.sale_id
        )
        self.migrated_payment = new_apps.get_model(
            'sales',
            'SalePayment',
        ).objects.get(sale_id=self.sale_id)

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_existing_cash_sale_data_is_backfilled_for_receipts(self):
        self.assertEqual(
            self.migrated_line.gross_line_total,
            Decimal('30.00'),
        )
        self.assertEqual(self.migrated_line.discount_amount, Decimal('0.00'))
        self.assertEqual(self.migrated_line.discount_type, 'none')
        self.assertEqual(self.migrated_payment.method, 'cash')
        self.assertEqual(self.migrated_payment.amount, Decimal('40.00'))
        self.assertEqual(self.migrated_payment.reference, '')
        self.assertEqual(self.migrated_sale.discount_beneficiary_key, '')
