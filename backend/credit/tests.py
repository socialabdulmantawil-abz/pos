from datetime import datetime, timedelta, timezone as datetime_timezone
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.db.models import Sum
from django.test import Client, TestCase

from accounts.models import User, UserBranch
from catalog.credit import INITIAL_UTANG_LIMIT
from organizations.models import Branch, Business

from .models import (
    CreditAccount,
    CreditInstallment,
    CreditLimitAdjustment,
    CreditLoan,
    CreditPayment,
    Customer,
)
from .services import installment_schedule


class CreditLedgerAPITests(TestCase):
    def setUp(self):
        self.client = Client()
        self.business = Business.objects.create(code='STORE-A', name='Store A')
        self.other_business = Business.objects.create(code='STORE-B', name='Store B')
        self.main_branch = Branch.objects.create(
            business=self.business,
            code='MAIN',
            name='Main',
            is_main=True,
        )
        self.north_branch = Branch.objects.create(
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
        for branch in (self.main_branch, self.north_branch):
            UserBranch.objects.create(
                business=self.business,
                user=self.manager,
                branch=branch,
            )

    def create_customer(self, full_name='Customer One', phone='09171234567'):
        self.client.force_login(self.manager)
        response = self.client.post(
            '/api/v1/credit/customers',
            data={'full_name': full_name, 'phone': phone},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        return Customer.objects.get(id=response.json()['id'])

    def create_loan(
        self,
        customer,
        principal='100.00',
        repayment_plan=CreditLoan.FULL_MONTH,
        branch=None,
        request_id=None,
        user=None,
    ):
        self.client.force_login(user or self.manager)
        return self.client.post(
            f'/api/v1/credit/customers/{customer.id}/loans',
            data={
                'branch_id': str((branch or self.main_branch).id),
                'principal': principal,
                'repayment_plan': repayment_plan,
                'request_id': str(request_id or uuid4()),
            },
            content_type='application/json',
        )

    def create_payment(
        self,
        loan,
        amount,
        branch=None,
        request_id=None,
    ):
        self.client.force_login(self.manager)
        return self.client.post(
            f'/api/v1/credit/loans/{loan.id}/payments',
            data={
                'branch_id': str((branch or self.main_branch).id),
                'amount': amount,
                'request_id': str(request_id or uuid4()),
            },
            content_type='application/json',
        )

    def test_customer_registration_creates_initial_credit_account(self):
        customer = self.create_customer()

        self.assertEqual(customer.full_name, 'Customer One')
        self.assertEqual(customer.phone, '09171234567')
        account = CreditAccount.objects.get(customer=customer)
        self.assertEqual(account.current_limit, INITIAL_UTANG_LIMIT)

    def test_credit_endpoints_are_limited_to_owner_and_manager(self):
        customer = self.create_customer()
        self.client.force_login(self.cashier)

        list_response = self.client.get('/api/v1/credit/customers')
        create_response = self.client.post(
            '/api/v1/credit/customers',
            data={'full_name': 'Another Customer', 'phone': '09990000000'},
            content_type='application/json',
        )
        account_response = self.client.get(
            f'/api/v1/credit/customers/{customer.id}/account'
        )

        self.assertEqual(list_response.status_code, 403)
        self.assertEqual(create_response.status_code, 403)
        self.assertEqual(account_response.status_code, 403)

    def test_manager_must_be_assigned_to_branch_but_owner_can_use_any_branch(self):
        customer = self.create_customer()
        unassigned_branch = Branch.objects.create(
            business=self.business,
            code='SOUTH',
            name='South',
        )

        manager_response = self.create_loan(
            customer,
            branch=unassigned_branch,
        )
        self.assertEqual(manager_response.status_code, 403)

        self.client.force_login(self.owner)
        owner_response = self.create_loan(
            customer,
            branch=unassigned_branch,
            user=self.owner,
        )
        self.assertEqual(owner_response.status_code, 200, owner_response.content)

    def test_credit_customer_data_is_business_scoped(self):
        customer = self.create_customer()
        other_owner = User.objects.create_user(
            employee_number='OWNER-B',
            business=self.other_business,
            pin='123456',
            full_name='Other Owner',
            role=User.ROLE_OWNER,
        )
        self.client.force_login(other_owner)

        response = self.client.get(
            f'/api/v1/credit/customers/{customer.id}/account'
        )

        self.assertEqual(response.status_code, 404)

    def test_credit_summary_returns_initial_limit_and_borrowing_eligibility(self):
        customer = self.create_customer()
        self.client.force_login(self.manager)

        response = self.client.get(
            f'/api/v1/credit/customers/{customer.id}/account'
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['current_limit'], '20000.00')
        self.assertEqual(response.json()['outstanding_balance'], '0.00')
        self.assertTrue(response.json()['eligible_to_borrow'])

    def test_four_weekly_schedule_splits_cents_and_is_idempotent(self):
        customer = self.create_customer()
        request_id = uuid4()
        response = self.create_loan(
            customer,
            principal='100.01',
            repayment_plan=CreditLoan.FOUR_WEEKLY,
            request_id=request_id,
        )
        retry = self.create_loan(
            customer,
            principal='100.01',
            repayment_plan=CreditLoan.FOUR_WEEKLY,
            request_id=request_id,
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(response.json()['id'], retry.json()['id'])
        loan = CreditLoan.objects.get(request_id=request_id)
        installments = list(loan.installments.order_by('number'))
        self.assertEqual(
            [item.amount for item in installments],
            [
                Decimal('25.00'),
                Decimal('25.00'),
                Decimal('25.00'),
                Decimal('25.01'),
            ],
        )
        self.assertEqual(
            [
                (installments[index].due_at - installments[index - 1].due_at).days
                for index in range(1, 4)
            ],
            [7, 7, 7],
        )
        self.assertEqual(
            CreditLoan.objects.filter(account=customer.credit_account).count(),
            1,
        )

    def test_monthly_plan_uses_same_calendar_date_and_clamps_month_end(self):
        opened_at = datetime(2026, 1, 31, 12, 0, tzinfo=datetime_timezone.utc)

        schedule = installment_schedule(
            Decimal('100.00'),
            CreditLoan.FULL_MONTH,
            opened_at,
        )

        self.assertEqual(
            schedule[0][2],
            datetime(2026, 2, 28, 12, 0, tzinfo=datetime_timezone.utc),
        )

    def test_loan_cannot_exceed_initial_credit_limit(self):
        customer = self.create_customer()

        response = self.create_loan(customer, principal='20000.01')

        self.assertEqual(response.status_code, 400)
        self.assertFalse(CreditLoan.objects.filter(account=customer.credit_account).exists())

    def test_new_credit_requires_75_percent_of_aggregate_open_principal_repaid(self):
        customer = self.create_customer()
        first_response = self.create_loan(customer, principal='1000.00')
        first_loan = CreditLoan.objects.get(id=first_response.json()['id'])
        payment_response = self.create_payment(first_loan, '750.00')
        self.assertEqual(payment_response.status_code, 200, payment_response.content)

        second_response = self.create_loan(customer, principal='100.00')
        self.assertEqual(second_response.status_code, 200, second_response.content)
        second_loan = CreditLoan.objects.get(id=second_response.json()['id'])

        blocked_response = self.create_loan(customer, principal='1.00')
        self.assertEqual(blocked_response.status_code, 400)

        payment = self.create_payment(second_loan, '75.00')
        self.assertEqual(payment.status_code, 200, payment.content)
        allowed_response = self.create_loan(customer, principal='1.00')
        self.assertEqual(allowed_response.status_code, 200, allowed_response.content)

    def test_on_time_full_repayment_increases_limit_once_and_payment_retry_is_safe(self):
        customer = self.create_customer()
        loan_response = self.create_loan(customer, principal='100.00')
        loan = CreditLoan.objects.get(id=loan_response.json()['id'])
        request_id = uuid4()

        first = self.create_payment(loan, '100.00', request_id=request_id)
        retry = self.create_payment(loan, '100.00', request_id=request_id)

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(first.json()['id'], retry.json()['id'])
        loan.refresh_from_db()
        customer.credit_account.refresh_from_db()
        self.assertEqual(loan.status, CreditLoan.PAID)
        self.assertTrue(loan.repaid_on_time)
        self.assertEqual(customer.credit_account.current_limit, Decimal('23000.00'))
        self.assertEqual(
            CreditLimitAdjustment.objects.filter(
                loan=loan,
                kind=CreditLimitAdjustment.ON_TIME_INCREASE,
            ).count(),
            1,
        )
        self.assertEqual(CreditPayment.objects.filter(loan=loan).count(), 1)

    def test_overdue_reduces_limit_once_blocks_new_utang_until_full_balance_paid(self):
        customer = self.create_customer()
        loan_response = self.create_loan(
            customer,
            principal='100.00',
            repayment_plan=CreditLoan.FOUR_WEEKLY,
        )
        loan = CreditLoan.objects.get(id=loan_response.json()['id'])
        overdue_time = loan.opened_at + timedelta(days=8)

        with patch('credit.services.timezone.now', return_value=overdue_time):
            blocked = self.create_loan(customer, principal='1.00')
        self.assertEqual(blocked.status_code, 400)
        customer.credit_account.refresh_from_db()
        loan.refresh_from_db()
        self.assertEqual(customer.credit_account.current_limit, Decimal('17000.00'))
        self.assertIsNotNone(loan.overdue_at)

        with patch('credit.services.timezone.now', return_value=overdue_time):
            retry_blocked = self.create_loan(customer, principal='1.00')
        self.assertEqual(retry_blocked.status_code, 400)
        customer.credit_account.refresh_from_db()
        self.assertEqual(customer.credit_account.current_limit, Decimal('17000.00'))
        self.assertEqual(
            CreditLimitAdjustment.objects.filter(
                loan=loan,
                kind=CreditLimitAdjustment.OVERDUE_DECREASE,
            ).count(),
            1,
        )

        with patch('credit.services.timezone.now', return_value=overdue_time):
            partial_payment = self.create_payment(
                loan,
                '25.00',
                branch=self.north_branch,
            )
        self.assertEqual(partial_payment.status_code, 200, partial_payment.content)
        self.assertEqual(
            CreditPayment.objects.get(id=partial_payment.json()['id']).branch,
            self.north_branch,
        )
        with patch('credit.services.timezone.now', return_value=overdue_time):
            still_blocked = self.create_loan(customer, principal='1.00')
        self.assertEqual(still_blocked.status_code, 400)

        with patch('credit.services.timezone.now', return_value=overdue_time):
            settled = self.create_payment(
                loan,
                '75.00',
                branch=self.north_branch,
            )
        self.assertEqual(settled.status_code, 200, settled.content)
        loan.refresh_from_db()
        self.assertEqual(loan.status, CreditLoan.PAID)
        self.assertFalse(loan.repaid_on_time)
        customer.credit_account.refresh_from_db()
        self.assertEqual(customer.credit_account.current_limit, Decimal('17000.00'))

        with patch('credit.services.timezone.now', return_value=overdue_time):
            new_loan = self.create_loan(customer, principal='1.00')
        self.assertEqual(new_loan.status_code, 200, new_loan.content)

    def test_repayment_can_be_received_at_another_branch(self):
        customer = self.create_customer()
        loan_response = self.create_loan(
            customer,
            principal='100.00',
            branch=self.main_branch,
        )
        loan = CreditLoan.objects.get(id=loan_response.json()['id'])

        response = self.create_payment(
            loan,
            '100.00',
            branch=self.north_branch,
        )

        self.assertEqual(response.status_code, 200, response.content)
        payment = CreditPayment.objects.get(id=response.json()['id'])
        self.assertEqual(payment.branch, self.north_branch)
        self.assertEqual(payment.loan.branch, self.main_branch)

    def test_payment_retry_with_different_amount_is_rejected(self):
        customer = self.create_customer()
        loan_response = self.create_loan(customer, principal='100.00')
        loan = CreditLoan.objects.get(id=loan_response.json()['id'])
        request_id = uuid4()
        first = self.create_payment(loan, '25.00', request_id=request_id)
        conflict = self.create_payment(loan, '30.00', request_id=request_id)

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(CreditPayment.objects.filter(loan=loan).count(), 1)
        self.assertEqual(
            CreditInstallment.objects.filter(loan=loan)
            .first()
            .allocations.aggregate(total=Sum('amount'))['total'],
            Decimal('25.00'),
        )
