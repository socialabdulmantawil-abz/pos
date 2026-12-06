from decimal import Decimal
from uuid import uuid4

from django.test import Client, TestCase

from accounts.models import User, UserBranch
from catalog.models import Category, Product
from inventory.models import InventoryBalance, InventoryMovement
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

# Create your tests here.
