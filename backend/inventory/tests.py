from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.test import Client, TestCase
from django.utils import timezone

from accounts.models import User, UserBranch
from catalog.models import Category, Product, ProductUnit, UnitCost
from inventory.models import (
    InventoryBalance,
    InventoryMovement,
    StockCount,
    StockCountLine,
    StockBatch,
    StockReceipt,
    StockReceiptLine,
    StockTransfer,
    StockTransferLine,
)
from organizations.models import Branch, Business


class InventoryAPITests(TestCase):
    def setUp(self):
        self.client = Client()
        self.business = Business.objects.create(code='STORE-A', name='Store A')
        self.other_business = Business.objects.create(code='STORE-B', name='Store B')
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
        self.stock_clerk = User.objects.create_user(
            employee_number='STOCK-001',
            business=self.business,
            pin='123456',
            full_name='Stock Clerk',
            role=User.ROLE_STOCK_CLERK,
        )
        UserBranch.objects.create(
            business=self.business,
            user=self.manager,
            branch=self.branch,
        )
        UserBranch.objects.create(
            business=self.business,
            user=self.cashier,
            branch=self.branch,
        )
        UserBranch.objects.create(
            business=self.business,
            user=self.stock_clerk,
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

    def post_movement(
        self,
        movement_type,
        quantity_delta,
        *,
        branch=None,
        product=None,
        request_id=None,
        user=None,
        reason='Stock count',
    ):
        self.client.force_login(user or self.manager)
        return self.client.post(
            '/api/v1/inventory/movements',
            data={
                'branch_id': str((branch or self.branch).id),
                'product_id': str((product or self.product).id),
                'movement_type': movement_type,
                'quantity_delta': str(quantity_delta),
                'reason': reason,
                'request_id': str(request_id or uuid4()),
            },
            content_type='application/json',
        )

    def create_product_units(self):
        base_unit = ProductUnit.objects.create(
            business=self.business,
            product=self.product,
            name='kg',
            factor=Decimal('1'),
            is_base=True,
        )
        case_unit = ProductUnit.objects.create(
            business=self.business,
            product=self.product,
            name='case',
            factor=Decimal('12'),
            is_base=False,
        )
        return base_unit, case_unit

    def post_receipt(
        self,
        items,
        *,
        request_id=None,
        branch=None,
        user=None,
        supplier_name='Wholesale Supplier',
        supplier_reference='INV-100',
    ):
        self.client.force_login(user or self.manager)
        return self.client.post(
            '/api/v1/inventory/receipts',
            data={
                'branch_id': str((branch or self.branch).id),
                'supplier_name': supplier_name,
                'supplier_reference': supplier_reference,
                'items': items,
                'request_id': str(request_id or uuid4()),
            },
            content_type='application/json',
        )

    def post_transfer(
        self,
        items,
        *,
        request_id=None,
        source_branch=None,
        destination_branch=None,
        user=None,
    ):
        self.client.force_login(user or self.manager)
        return self.client.post(
            '/api/v1/inventory/transfers',
            data={
                'source_branch_id': str(
                    (source_branch or self.branch).id
                ),
                'destination_branch_id': str(
                    (destination_branch or self.other_branch).id
                ),
                'items': items,
                'request_id': str(request_id or uuid4()),
            },
            content_type='application/json',
        )

    def test_opening_stock_is_idempotent_and_visible_in_balances_and_history(self):
        request_id = uuid4()
        first = self.post_movement(
            InventoryMovement.OPENING,
            '20',
            request_id=request_id,
            reason='Initial count',
        )
        retry = self.post_movement(
            InventoryMovement.OPENING,
            '20.000000',
            request_id=request_id,
            reason='Initial count',
        )

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(first.json()['id'], retry.json()['id'])
        self.assertEqual(first.json()['balance_after'], '20.000000')
        self.assertEqual(InventoryMovement.objects.count(), 1)
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('20.000000'),
        )

        balance_response = self.client.get(
            f'/api/v1/inventory/balances?branch_id={self.branch.id}'
        )
        history_response = self.client.get(
            f'/api/v1/inventory/movements?branch_id={self.branch.id}'
        )
        self.assertEqual(balance_response.status_code, 200)
        self.assertEqual(balance_response.json()[0]['on_hand'], '20.000000')
        self.assertEqual(history_response.status_code, 200)
        self.assertEqual(len(history_response.json()), 1)

    def test_adjustment_updates_stock_and_rejects_negative_balance(self):
        self.post_movement(InventoryMovement.OPENING, '5')
        adjustment = self.post_movement(
            InventoryMovement.ADJUSTMENT,
            '-1.250000',
            reason='Damaged goods',
        )

        self.assertEqual(adjustment.status_code, 200, adjustment.content)
        self.assertEqual(adjustment.json()['balance_after'], '3.750000')

        rejected = self.post_movement(
            InventoryMovement.ADJUSTMENT,
            '-4',
            reason='Damaged goods',
        )

        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(InventoryMovement.objects.count(), 2)
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('3.750000'),
        )

    def test_zero_opening_stock_can_be_restocked_with_adjustment(self):
        adjustment_first = self.post_movement(
            InventoryMovement.ADJUSTMENT,
            '2.5',
            reason='Restock',
        )
        self.assertEqual(adjustment_first.status_code, 409)
        self.assertFalse(InventoryBalance.objects.exists())

        opening = self.post_movement(InventoryMovement.OPENING, '0')
        restock = self.post_movement(
            InventoryMovement.ADJUSTMENT,
            '2.5',
            reason='Restock',
        )

        self.assertEqual(opening.status_code, 200, opening.content)
        self.assertEqual(opening.json()['balance_after'], '0.000000')
        self.assertEqual(restock.status_code, 200, restock.content)
        self.assertEqual(restock.json()['balance_after'], '2.500000')

    def test_request_id_conflict_and_second_opening_are_rejected(self):
        request_id = uuid4()
        first = self.post_movement(
            InventoryMovement.OPENING,
            '5',
            request_id=request_id,
        )
        conflict = self.post_movement(
            InventoryMovement.OPENING,
            '6',
            request_id=request_id,
        )
        second_opening = self.post_movement(
            InventoryMovement.OPENING,
            '1',
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(second_opening.status_code, 409)
        self.assertEqual(InventoryMovement.objects.count(), 1)

    def test_cashier_cannot_adjust_inventory_and_manager_must_be_assigned(self):
        cashier_response = self.post_movement(
            InventoryMovement.OPENING,
            '5',
            user=self.cashier,
        )
        manager_response = self.post_movement(
            InventoryMovement.OPENING,
            '5',
            branch=self.other_branch,
        )

        self.assertEqual(cashier_response.status_code, 403)
        self.assertEqual(manager_response.status_code, 403)
        self.assertFalse(InventoryMovement.objects.exists())

    def test_owner_can_open_stock_at_any_branch_and_other_business_isolated(self):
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

        owner_response = self.post_movement(
            InventoryMovement.OPENING,
            '4',
            branch=self.other_branch,
            user=self.owner,
        )
        other_product_response = self.post_movement(
            InventoryMovement.OPENING,
            '4',
            product=other_product,
        )

        self.assertEqual(owner_response.status_code, 200, owner_response.content)
        self.assertEqual(other_product_response.status_code, 404)
        self.assertEqual(InventoryMovement.objects.count(), 1)

    def test_product_base_unit_cannot_change_after_stock_is_initialized(self):
        self.post_movement(InventoryMovement.OPENING, '10', user=self.owner)

        response = self.client.patch(
            f'/api/v1/products/{self.product.id}',
            data={
                'sku': self.product.sku,
                'name': self.product.name,
                'name_fil': '',
                'category_id': str(self.category.id),
                'base_unit': 'pc',
                'sold_by_weight': False,
                'vat_status': 'vatable',
                'discount_type': 'none',
                'is_active': True,
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 409)
        self.product.refresh_from_db()
        self.assertEqual(self.product.base_unit, 'kg')

    def test_receipt_converts_units_updates_stock_and_keeps_cost_snapshot(self):
        _, case_unit = self.create_product_units()
        original_cost = UnitCost.objects.create(
            business=self.business,
            product=self.product,
            amount=Decimal('20.0000'),
            effective_from=timezone.now(),
            created_by=self.owner,
        )

        response = self.post_receipt([
            {
                'product_unit_id': str(case_unit.id),
                'quantity': '2',
                'unit_cost': '300',
            },
        ])

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['supplier_name'], 'Wholesale Supplier')
        self.assertEqual(response.json()['supplier_reference'], 'INV-100')
        self.assertEqual(response.json()['items'][0]['quantity_base'], '24.000000')
        self.assertEqual(response.json()['items'][0]['base_unit_cost'], '25.0000')
        self.assertEqual(response.json()['items'][0]['line_total'], '600.0000000')
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('24.000000'),
        )
        movement = InventoryMovement.objects.get()
        self.assertEqual(movement.movement_type, InventoryMovement.RECEIPT)
        self.assertEqual(movement.quantity_delta, Decimal('24.000000'))
        self.assertIsNotNone(movement.receipt_line_id)
        self.assertEqual(StockReceipt.objects.count(), 1)
        self.assertEqual(StockReceiptLine.objects.count(), 1)
        self.assertEqual(UnitCost.objects.get().id, original_cost.id)

        list_response = self.client.get(
            f'/api/v1/inventory/receipts?branch_id={self.branch.id}'
        )
        detail_response = self.client.get(
            f'/api/v1/inventory/receipts/{response.json()["id"]}'
        )
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()), 1)
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(
            detail_response.json()['items'][0]['unit_name'],
            'case',
        )

    def test_receipt_retries_are_idempotent_and_conflicts_are_rejected(self):
        _, case_unit = self.create_product_units()
        request_id = uuid4()
        items = [{
            'product_unit_id': str(case_unit.id),
            'quantity': '2',
            'unit_cost': '300',
        }]

        first = self.post_receipt(items, request_id=request_id)
        retry = self.post_receipt(items, request_id=request_id)
        conflict = self.post_receipt(
            [{
                'product_unit_id': str(case_unit.id),
                'quantity': '3',
                'unit_cost': '300',
            }],
            request_id=request_id,
        )

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(first.json()['id'], retry.json()['id'])
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(StockReceipt.objects.count(), 1)
        self.assertEqual(InventoryMovement.objects.count(), 1)
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('24.000000'),
        )

    def test_receipt_requires_receiving_role_and_assigned_branch(self):
        _, case_unit = self.create_product_units()
        items = [{
            'product_unit_id': str(case_unit.id),
            'quantity': '1',
            'unit_cost': '300',
        }]

        cashier_response = self.post_receipt(items, user=self.cashier)
        unassigned_response = self.post_receipt(
            items,
            branch=self.other_branch,
        )

        self.assertEqual(cashier_response.status_code, 403)
        self.assertEqual(unassigned_response.status_code, 403)
        self.assertFalse(StockReceipt.objects.exists())
        self.assertFalse(InventoryBalance.objects.exists())

    def test_receipt_is_atomic_when_a_product_unit_is_outside_business(self):
        _, case_unit = self.create_product_units()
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
            factor=Decimal('1'),
            is_base=True,
        )

        response = self.post_receipt([
            {
                'product_unit_id': str(case_unit.id),
                'quantity': '2',
                'unit_cost': '300',
            },
            {
                'product_unit_id': str(other_unit.id),
                'quantity': '1',
                'unit_cost': '100',
            },
        ])

        self.assertEqual(response.status_code, 409)
        self.assertFalse(StockReceipt.objects.exists())
        self.assertFalse(StockReceiptLine.objects.exists())
        self.assertFalse(InventoryMovement.objects.exists())
        self.assertFalse(InventoryBalance.objects.exists())

    def test_transfer_preserves_manufacturer_expiration_date_and_is_idempotent(
        self,
    ):
        _, case_unit = self.create_product_units()
        expiration_date = date(2030, 12, 31)
        receipt = self.post_receipt([
            {
                'product_unit_id': str(case_unit.id),
                'quantity': '2',
                'unit_cost': '300',
                'expiration_date': expiration_date.isoformat(),
            },
        ])
        self.assertEqual(receipt.status_code, 200, receipt.content)
        self.assertEqual(
            receipt.json()['items'][0]['expiration_date'],
            expiration_date.isoformat(),
        )

        UserBranch.objects.create(
            business=self.business,
            user=self.manager,
            branch=self.other_branch,
        )
        request_id = uuid4()
        items = [{
            'product_id': str(self.product.id),
            'quantity_base': '10',
            'expiration_date': expiration_date.isoformat(),
        }]
        first = self.post_transfer(items, request_id=request_id)
        retry = self.post_transfer(items, request_id=request_id)
        conflict = self.post_transfer(
            [{
                'product_id': str(self.product.id),
                'quantity_base': '11',
                'expiration_date': expiration_date.isoformat(),
            }],
            request_id=request_id,
        )

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(first.json()['id'], retry.json()['id'])
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(first.json()['items'][0]['expiration_date'], '2030-12-31')
        self.assertEqual(
            first.json()['items'][0]['quantity_base'],
            '10.000000',
        )
        self.assertEqual(StockTransfer.objects.count(), 1)
        self.assertEqual(StockTransferLine.objects.count(), 1)
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('14.000000'),
        )
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.other_branch,
                product=self.product,
            ).on_hand,
            Decimal('10.000000'),
        )
        source_batch = StockBatch.objects.get(
            branch=self.branch,
            product=self.product,
            expiration_date=expiration_date,
        )
        destination_batch = StockBatch.objects.get(
            branch=self.other_branch,
            product=self.product,
            expiration_date=expiration_date,
        )
        self.assertEqual(source_batch.on_hand, Decimal('14.000000'))
        self.assertEqual(destination_batch.on_hand, Decimal('10.000000'))
        self.assertEqual(
            InventoryMovement.objects.filter(
                movement_type=InventoryMovement.TRANSFER,
            ).count(),
            2,
        )

        list_response = self.client.get(
            f'/api/v1/inventory/transfers?branch_id={self.branch.id}'
        )
        detail_response = self.client.get(
            f'/api/v1/inventory/transfers/{first.json()["id"]}'
        )
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()), 1)
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(
            detail_response.json()['items'][0]['expiration_date'],
            '2030-12-31',
        )

    def test_transfer_permissions_require_assigned_branches_and_allowed_roles(
        self,
    ):
        _, case_unit = self.create_product_units()
        self.post_receipt([
            {
                'product_unit_id': str(case_unit.id),
                'quantity': '1',
                'unit_cost': '300',
            },
        ])
        items = [{
            'product_id': str(self.product.id),
            'quantity_base': '5',
            'expiration_date': None,
        }]

        cashier_response = self.post_transfer(
            items,
            user=self.cashier,
        )
        unassigned_response = self.post_transfer(items)
        self.assertEqual(cashier_response.status_code, 403)
        self.assertEqual(unassigned_response.status_code, 403)
        self.assertFalse(StockTransfer.objects.exists())

        UserBranch.objects.create(
            business=self.business,
            user=self.manager,
            branch=self.other_branch,
        )
        manager_response = self.post_transfer(items)
        self.assertEqual(manager_response.status_code, 200, manager_response.content)

        UserBranch.objects.create(
            business=self.business,
            user=self.stock_clerk,
            branch=self.other_branch,
        )
        stock_clerk_response = self.post_transfer(
            items,
            user=self.stock_clerk,
        )
        self.assertEqual(
            stock_clerk_response.status_code,
            200,
            stock_clerk_response.content,
        )

    def test_transfer_rejects_insufficient_expiration_batch(self):
        _, case_unit = self.create_product_units()
        expiration_date = date(2030, 12, 31)
        self.post_receipt([
            {
                'product_unit_id': str(case_unit.id),
                'quantity': '1',
                'unit_cost': '300',
                'expiration_date': expiration_date.isoformat(),
            },
        ])
        UserBranch.objects.create(
            business=self.business,
            user=self.manager,
            branch=self.other_branch,
        )

        response = self.post_transfer([
            {
                'product_id': str(self.product.id),
                'quantity_base': '13',
                'expiration_date': expiration_date.isoformat(),
            },
        ])

        self.assertEqual(response.status_code, 409)
        self.assertFalse(StockTransfer.objects.exists())
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('12.000000'),
        )
        self.assertFalse(
            InventoryBalance.objects.filter(
                branch=self.other_branch,
                product=self.product,
            ).exists()
        )

    def create_stock_count(
        self,
        *,
        user=None,
        branch=None,
        note='Monthly count',
        request_id=None,
    ):
        self.client.force_login(user or self.manager)
        return self.client.post(
            '/api/v1/inventory/counts',
            data={
                'branch_id': str((branch or self.branch).id),
                'note': note,
                'request_id': str(request_id or uuid4()),
            },
            content_type='application/json',
        )

    def update_stock_count(self, count_id, items, *, user=None):
        self.client.force_login(user or self.manager)
        return self.client.patch(
            f'/api/v1/inventory/counts/{count_id}',
            data={'items': items},
            content_type='application/json',
        )

    def post_stock_count(self, count_id, *, user=None):
        self.client.force_login(user or self.manager)
        return self.client.post(f'/api/v1/inventory/counts/{count_id}/post')

    def test_stock_count_draft_snapshots_all_active_products_and_is_idempotent(self):
        second_product = Product.objects.create(
            business=self.business,
            sku='CANNED-001',
            name='Canned Goods',
            category=self.category,
            base_unit='pc',
        )
        Product.objects.create(
            business=self.business,
            sku='OLD-001',
            name='Inactive Product',
            category=self.category,
            base_unit='pc',
            is_active=False,
        )
        request_id = uuid4()
        first = self.create_stock_count(
            note='  Month-end count  ',
            request_id=request_id,
        )
        retry = self.create_stock_count(
            note='Month-end count',
            request_id=request_id,
        )
        conflict = self.create_stock_count(
            note='Different count',
            request_id=request_id,
        )

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(first.json()['id'], retry.json()['id'])
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(StockCount.objects.count(), 1)
        self.assertEqual(StockCountLine.objects.count(), 2)
        count_data = first.json()
        self.assertEqual(count_data['status'], StockCount.DRAFT)
        self.assertEqual(count_data['note'], 'Month-end count')
        self.assertEqual(
            [item['sku'] for item in count_data['items']],
            ['CANNED-001', 'RICE-001'],
        )
        self.assertEqual(
            [item['product_id'] for item in count_data['items']],
            [str(second_product.id), str(self.product.id)],
        )
        self.assertTrue(all(
            item['counted_quantity'] is None
            and item['system_quantity'] is None
            and item['variance'] is None
            for item in count_data['items']
        ))
        self.assertFalse(InventoryMovement.objects.exists())
        self.assertFalse(InventoryBalance.objects.exists())

    def test_stock_count_drafts_are_edited_then_posted_as_opening_and_adjustments(self):
        second_product = Product.objects.create(
            business=self.business,
            sku='CANNED-001',
            name='Canned Goods',
            category=self.category,
            base_unit='pc',
        )
        draft = self.create_stock_count(user=self.stock_clerk, note='First count')
        count_id = draft.json()['id']

        partial = self.update_stock_count(
            count_id,
            [{
                'product_id': str(self.product.id),
                'counted_quantity': '20',
            }],
            user=self.stock_clerk,
        )
        self.assertEqual(partial.status_code, 200, partial.content)
        incomplete_post = self.post_stock_count(count_id, user=self.stock_clerk)
        self.assertEqual(incomplete_post.status_code, 409)
        self.assertEqual(
            StockCount.objects.get(id=count_id).status,
            StockCount.DRAFT,
        )
        self.assertFalse(InventoryMovement.objects.exists())

        complete = self.update_stock_count(
            count_id,
            [
                {'product_id': str(self.product.id), 'counted_quantity': '20'},
                {'product_id': str(second_product.id), 'counted_quantity': '7.5'},
            ],
            user=self.stock_clerk,
        )
        self.assertEqual(complete.status_code, 200, complete.content)
        posted = self.post_stock_count(count_id, user=self.stock_clerk)
        self.assertEqual(posted.status_code, 200, posted.content)
        posted_data = posted.json()
        self.assertEqual(posted_data['status'], StockCount.POSTED)
        self.assertEqual(posted_data['posted_by_id'], str(self.stock_clerk.id))
        self.assertIsNotNone(posted_data['posted_at'])
        items_by_product = {
            item['product_id']: item
            for item in posted_data['items']
        }
        rice_item = items_by_product[str(self.product.id)]
        self.assertEqual(rice_item['counted_quantity'], '20.000000')
        self.assertEqual(rice_item['system_quantity'], '0.000000')
        self.assertEqual(rice_item['variance'], '20.000000')
        self.assertIsNotNone(rice_item['movement_id'])
        canned_item = items_by_product[str(second_product.id)]
        self.assertEqual(canned_item['counted_quantity'], '7.500000')
        self.assertEqual(canned_item['variance'], '7.500000')
        movements = list(InventoryMovement.objects.order_by('product__sku'))
        self.assertEqual(len(movements), 2)
        self.assertEqual(
            [movement.movement_type for movement in movements],
            [InventoryMovement.OPENING, InventoryMovement.OPENING],
        )
        self.assertEqual(
            [movement.quantity_delta for movement in movements],
            [Decimal('7.500000'), Decimal('20.000000')],
        )
        self.assertTrue(all(
            movement.stock_count_line_id is not None
            for movement in movements
        ))

        second_draft = self.create_stock_count(note='Second count')
        second_id = second_draft.json()['id']
        self.update_stock_count(
            second_id,
            [
                {'product_id': str(self.product.id), 'counted_quantity': '20'},
                {'product_id': str(second_product.id), 'counted_quantity': '5'},
            ],
        )
        second_posted = self.post_stock_count(second_id)
        self.assertEqual(second_posted.status_code, 200, second_posted.content)
        second_items = {
            item['product_id']: item
            for item in second_posted.json()['items']
        }
        self.assertEqual(
            second_items[str(self.product.id)]['system_quantity'],
            '20.000000',
        )
        self.assertEqual(
            second_items[str(self.product.id)]['variance'],
            '0.000000',
        )
        self.assertIsNone(second_items[str(self.product.id)]['movement_id'])
        self.assertEqual(
            second_items[str(second_product.id)]['system_quantity'],
            '7.500000',
        )
        self.assertEqual(
            second_items[str(second_product.id)]['variance'],
            '-2.500000',
        )
        self.assertIsNotNone(
            second_items[str(second_product.id)]['movement_id']
        )
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('20.000000'),
        )
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=second_product,
            ).on_hand,
            Decimal('5.000000'),
        )
        adjustment = InventoryMovement.objects.get(
            movement_type=InventoryMovement.ADJUSTMENT,
        )
        self.assertEqual(adjustment.quantity_delta, Decimal('-2.500000'))
        self.assertEqual(adjustment.balance_after, Decimal('5.000000'))
        self.assertEqual(InventoryMovement.objects.count(), 3)

        repost = self.post_stock_count(second_id)
        self.assertEqual(repost.status_code, 200, repost.content)
        self.assertEqual(repost.json()['id'], second_id)
        self.assertEqual(InventoryMovement.objects.count(), 3)
        late_edit = self.update_stock_count(
            second_id,
            [{'product_id': str(self.product.id), 'counted_quantity': '19'}],
        )
        self.assertEqual(late_edit.status_code, 409)

    def test_zero_first_count_records_opening_and_later_counts_adjust_stock(self):
        draft = self.create_stock_count()
        count_id = draft.json()['id']
        self.update_stock_count(
            count_id,
            [{'product_id': str(self.product.id), 'counted_quantity': '0'}],
        )
        posted = self.post_stock_count(count_id)
        self.assertEqual(posted.status_code, 200, posted.content)
        item = posted.json()['items'][0]
        self.assertEqual(item['system_quantity'], '0.000000')
        self.assertEqual(item['variance'], '0.000000')
        self.assertIsNotNone(item['movement_id'])
        opening = InventoryMovement.objects.get()
        self.assertEqual(opening.movement_type, InventoryMovement.OPENING)
        self.assertEqual(opening.quantity_delta, Decimal('0.000000'))
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('0.000000'),
        )

        second = self.create_stock_count()
        self.update_stock_count(
            second.json()['id'],
            [{'product_id': str(self.product.id), 'counted_quantity': '4.25'}],
        )
        second_posted = self.post_stock_count(second.json()['id'])
        self.assertEqual(second_posted.status_code, 200, second_posted.content)
        adjustment = InventoryMovement.objects.get(
            movement_type=InventoryMovement.ADJUSTMENT,
        )
        self.assertEqual(adjustment.quantity_delta, Decimal('4.250000'))
        self.assertEqual(adjustment.balance_after, Decimal('4.250000'))
        self.assertEqual(
            InventoryBalance.objects.get(
                branch=self.branch,
                product=self.product,
            ).on_hand,
            Decimal('4.250000'),
        )

    def test_stock_count_permissions_branch_assignment_and_business_isolation(self):
        cashier_create = self.create_stock_count(user=self.cashier)
        self.assertEqual(cashier_create.status_code, 403)
        unassigned_clerk = User.objects.create_user(
            employee_number='STOCK-002',
            business=self.business,
            pin='123456',
            full_name='Unassigned Clerk',
            role=User.ROLE_STOCK_CLERK,
        )
        unassigned_create = self.create_stock_count(user=unassigned_clerk)
        self.assertEqual(unassigned_create.status_code, 403)
        unassigned_branch = self.create_stock_count(
            branch=self.other_branch,
            user=self.manager,
        )
        self.assertEqual(unassigned_branch.status_code, 403)
        self.assertFalse(StockCount.objects.exists())

        owner_other_branch = self.create_stock_count(
            branch=self.other_branch,
            user=self.owner,
        )
        self.assertEqual(owner_other_branch.status_code, 200, owner_other_branch.content)
        self.assertEqual(
            owner_other_branch.json()['created_by_id'],
            str(self.owner.id),
        )
        count_id = owner_other_branch.json()['id']

        cashier_update = self.update_stock_count(
            count_id,
            [{'product_id': str(self.product.id), 'counted_quantity': '1'}],
            user=self.cashier,
        )
        cashier_post = self.post_stock_count(count_id, user=self.cashier)
        self.assertEqual(cashier_update.status_code, 403)
        self.assertEqual(cashier_post.status_code, 403)

        clerk_update = self.update_stock_count(
            count_id,
            [{'product_id': str(self.product.id), 'counted_quantity': '1'}],
            user=self.stock_clerk,
        )
        clerk_post = self.post_stock_count(count_id, user=self.stock_clerk)
        self.assertEqual(clerk_update.status_code, 403)
        self.assertEqual(clerk_post.status_code, 403)

        other_owner = User.objects.create_user(
            employee_number='OWNER-B',
            business=self.other_business,
            pin='123456',
            full_name='Other Owner',
            role=User.ROLE_OWNER,
        )
        self.client.force_login(other_owner)
        other_business_detail = self.client.get(
            f'/api/v1/inventory/counts/{count_id}'
        )
        self.assertEqual(other_business_detail.status_code, 404)
        other_business_create = self.client.post(
            '/api/v1/inventory/counts',
            data={
                'branch_id': str(self.branch.id),
                'note': 'Cross business',
                'request_id': str(uuid4()),
            },
            content_type='application/json',
        )
        self.assertEqual(other_business_create.status_code, 404)

        self.client.force_login(self.cashier)
        cashier_other_branch = self.client.get(
            f'/api/v1/inventory/counts/{count_id}'
        )
        self.assertEqual(cashier_other_branch.status_code, 403)

        own_branch_count = self.create_stock_count(user=self.stock_clerk)
        self.client.force_login(self.cashier)
        cashier_detail = self.client.get(
            f'/api/v1/inventory/counts/{own_branch_count.json()["id"]}'
        )
        self.assertEqual(cashier_detail.status_code, 200, cashier_detail.content)
        list_response = self.client.get(
            f'/api/v1/inventory/counts?branch_id={self.branch.id}'
        )
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()), 1)

    def test_stock_count_update_validation_and_atomic_base_unit_failure(self):
        second_product = Product.objects.create(
            business=self.business,
            sku='CANNED-001',
            name='Canned Goods',
            category=self.category,
            base_unit='pc',
        )
        draft = self.create_stock_count()
        count_id = draft.json()['id']
        other_category = Category.objects.create(
            business=self.other_business,
            name='Other',
        )
        unknown_product = Product.objects.create(
            business=self.other_business,
            sku='OTHER-001',
            name='Other',
            category=other_category,
            base_unit='pc',
        )
        unknown = self.update_stock_count(
            count_id,
            [{'product_id': str(unknown_product.id), 'counted_quantity': '1'}],
        )
        duplicate = self.update_stock_count(
            count_id,
            [
                {'product_id': str(self.product.id), 'counted_quantity': '1'},
                {'product_id': str(self.product.id), 'counted_quantity': '2'},
            ],
        )
        negative = self.update_stock_count(
            count_id,
            [{'product_id': str(self.product.id), 'counted_quantity': '-1'}],
        )
        self.assertEqual(unknown.status_code, 409)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(negative.status_code, 422)
        self.assertFalse(
            StockCountLine.objects.filter(
                count_id=count_id,
                counted_quantity__isnull=False,
            ).exists()
        )

        self.update_stock_count(
            count_id,
            [
                {'product_id': str(self.product.id), 'counted_quantity': '3'},
                {'product_id': str(second_product.id), 'counted_quantity': '2'},
            ],
        )
        Product.objects.filter(id=second_product.id).update(base_unit='box')
        failed_post = self.post_stock_count(count_id)
        self.assertEqual(failed_post.status_code, 409)
        self.assertEqual(
            StockCount.objects.get(id=count_id).status,
            StockCount.DRAFT,
        )
        self.assertFalse(InventoryMovement.objects.exists())
        self.assertFalse(InventoryBalance.objects.exists())
        self.assertTrue(
            StockCountLine.objects.filter(
                count_id=count_id,
                system_quantity__isnull=True,
            ).exists()
        )
