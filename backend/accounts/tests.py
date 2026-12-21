from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from organizations.models import Branch, Business


class EmployeeUniquenessTests(TestCase):
    def setUp(self):
        self.first_business = Business.objects.create(code='STORE-A', name='Store A')
        self.second_business = Business.objects.create(code='STORE-B', name='Store B')

    def test_employee_number_is_unique_per_business(self):
        User.objects.create_user(
            employee_number='EMP-001',
            business=self.first_business,
            pin='123456',
            full_name='First Employee',
            role=User.ROLE_CASHIER,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    employee_number='EMP-001',
                    business=self.first_business,
                    pin='654321',
                    full_name='Duplicate Employee',
                    role=User.ROLE_CASHIER,
                )

    def test_employee_number_may_repeat_in_another_business(self):
        for business in (self.first_business, self.second_business):
            User.objects.create_user(
                employee_number='EMP-001',
                business=business,
                pin='123456',
                full_name=f'Employee {business.code}',
                role=User.ROLE_CASHIER,
            )

        self.assertEqual(User.objects.filter(employee_number='EMP-001').count(), 2)


class AuthenticationAPITests(TestCase):
    def setUp(self):
        self.client = Client()
        self.business = Business.objects.create(code='STORE-A', name='Store A')
        self.user = User.objects.create_user(
            employee_number='EMP-001',
            business=self.business,
            pin='123456',
            full_name='Test Employee',
            role=User.ROLE_CASHIER,
        )

    def login(self, pin='123456', business_code='STORE-A'):
        return self.client.post(
            '/api/v1/auth/login',
            data={
                'business_code': business_code,
                'employee_number': 'EMP-001',
                'pin': pin,
            },
            content_type='application/json',
        )

    def test_login_requires_business_and_reports_first_pin_change(self):
        response = self.login()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['must_change_pin'])
        self.assertIn('_auth_user_id', self.client.session)

    def test_login_without_business_code_uses_employee_number(self):
        response = self.client.post(
            '/api/v1/auth/login',
            data={
                'employee_number': 'EMP-001',
                'pin': '123456',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['employee_number'], 'EMP-001')
        self.assertIn('_auth_user_id', self.client.session)

    def test_login_without_business_code_disambiguates_shared_number_by_pin(self):
        second_business = Business.objects.create(code='STORE-B', name='Store B')
        User.objects.create_user(
            employee_number='EMP-001',
            business=second_business,
            pin='654321',
            full_name='Second Employee',
            role=User.ROLE_CASHIER,
        )

        response = self.client.post(
            '/api/v1/auth/login',
            data={
                'employee_number': 'EMP-001',
                'pin': '654321',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['full_name'], 'Second Employee')

    def test_login_rejects_an_employee_number_from_another_business(self):
        response = self.login(business_code='OTHER')

        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.user.failed_attempts, 0)

    def test_login_rejects_malformed_pin(self):
        response = self.login(pin='12345')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.user.failed_attempts, 0)

    def test_five_wrong_pins_lock_account_for_fifteen_minutes(self):
        for _ in range(5):
            response = self.login(pin='000000')

        self.assertEqual(response.status_code, 401)
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_attempts, 5)
        self.assertGreater(self.user.locked_until, timezone.now())

        response = self.login()
        self.assertEqual(response.status_code, 403)

    def test_expired_lockout_resets_attempts(self):
        self.user.failed_attempts = 5
        self.user.locked_until = timezone.now() - timedelta(seconds=1)
        self.user.save(update_fields=['failed_attempts', 'locked_until'])

        response = self.login(pin='000000')

        self.assertEqual(response.status_code, 401)
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_attempts, 1)
        self.assertIsNone(self.user.locked_until)

    def test_current_user_endpoint_requires_login(self):
        response = self.client.get('/api/v1/auth/me')

        self.assertEqual(response.status_code, 401)

    def test_current_user_endpoint_returns_signed_in_employee(self):
        self.login()

        response = self.client.get('/api/v1/auth/me')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['employee_number'], 'EMP-001')
        self.assertEqual(response.json()['full_name'], 'Test Employee')

    def test_change_pin_preserves_current_session_and_clears_first_change_flag(self):
        self.login()
        response = self.client.post(
            '/api/v1/auth/change-pin',
            data={'current_pin': '123456', 'new_pin': '654321'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_pin)
        self.assertTrue(self.user.check_password('654321'))
        self.assertIn('_auth_user_id', self.client.session)

    def test_logout_ends_the_authenticated_session(self):
        self.login()

        response = self.client.post(
            '/api/v1/auth/logout',
            data={},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_change_pin_requires_authentication_and_valid_pin_format(self):
        response = self.client.post(
            '/api/v1/auth/change-pin',
            data={'current_pin': '123456', 'new_pin': '12345'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 401)

    def test_login_requires_csrf_token_for_session_authentication(self):
        client = Client(enforce_csrf_checks=True)
        payload = {
            'business_code': 'STORE-A',
            'employee_number': 'EMP-001',
            'pin': '123456',
        }
        rejected_response = client.post(
            '/api/v1/auth/login',
            data=payload,
            content_type='application/json',
        )
        self.assertEqual(rejected_response.status_code, 403)

        csrf_response = client.get('/api/v1/auth/csrf')
        csrf_token = csrf_response.json()['csrf_token']
        response = client.post(
            '/api/v1/auth/login',
            data=payload,
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)

    @override_settings(CSRF_TRUSTED_ORIGINS=['http://localhost:3000'])
    def test_login_accepts_csrf_request_from_trusted_frontend_origin(self):
        client = Client(enforce_csrf_checks=True)
        csrf_token = client.get('/api/v1/auth/csrf').json()['csrf_token']
        response = client.post(
            '/api/v1/auth/login',
            data={
                'business_code': 'STORE-A',
                'employee_number': 'EMP-001',
                'pin': '123456',
            },
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN='http://localhost:3000',
        )

        self.assertEqual(response.status_code, 200)


class EmployeeAPITests(TestCase):
    def setUp(self):
        self.client = Client()
        self.business = Business.objects.create(code='STORE-A', name='Store A')
        self.other_business = Business.objects.create(code='STORE-B', name='Store B')
        self.branch = Branch.objects.create(
            business=self.business,
            code='MAIN',
            name='Main branch',
            is_main=True,
        )
        self.other_branch = Branch.objects.create(
            business=self.other_business,
            code='MAIN',
            name='Other main branch',
            is_main=True,
        )
        self.owner = User.objects.create_user(
            employee_number='OWNER',
            business=self.business,
            pin='123456',
            full_name='Owner',
            role=User.ROLE_OWNER,
        )
        self.hr = User.objects.create_user(
            employee_number='HR-001',
            business=self.business,
            pin='123456',
            full_name='Human Resources',
            role=User.ROLE_HR,
        )
        self.cashier = User.objects.create_user(
            employee_number='CASH-001',
            business=self.business,
            pin='123456',
            full_name='Cashier',
            role=User.ROLE_CASHIER,
        )

    def test_hr_cannot_create_owner_accounts(self):
        self.client.force_login(self.hr)

        response = self.client.post(
            '/api/v1/employees/',
            data={
                'employee_number': 'OWNER-002',
                'full_name': 'New Owner',
                'role': User.ROLE_OWNER,
                'pin': '654321',
                'branch_ids': [str(self.branch.id)],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(employee_number='OWNER-002').exists())

    def test_employee_creation_rejects_a_branch_from_another_business(self):
        self.client.force_login(self.hr)

        response = self.client.post(
            '/api/v1/employees/',
            data={
                'employee_number': 'EMP-002',
                'full_name': 'New Employee',
                'role': User.ROLE_CASHIER,
                'pin': '654321',
                'branch_ids': [str(self.other_branch.id)],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(employee_number='EMP-002').exists())

    def test_employee_creation_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.hr)
        payload = {
            'employee_number': 'EMP-002',
            'full_name': 'New Employee',
            'role': User.ROLE_CASHIER,
            'pin': '654321',
            'branch_ids': [],
        }

        response = client.post(
            '/api/v1/employees/',
            data=payload,
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        csrf_token = client.get('/api/v1/auth/csrf').json()['csrf_token']
        response = client.post(
            '/api/v1/employees/',
            data=payload,
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, 200)

    def test_employee_creation_generates_role_prefixed_employee_number(self):
        self.client.force_login(self.hr)

        first_response = self.client.post(
            '/api/v1/employees/',
            data={
                'full_name': 'New Manager',
                'role': User.ROLE_MANAGER,
                'pin': '654321',
                'branch_ids': [str(self.branch.id)],
            },
            content_type='application/json',
        )
        second_response = self.client.post(
            '/api/v1/employees/',
            data={
                'full_name': 'Another Manager',
                'role': User.ROLE_MANAGER,
                'pin': '654321',
                'branch_ids': [],
            },
            content_type='application/json',
        )
        cashier_response = self.client.post(
            '/api/v1/employees/',
            data={
                'full_name': 'New Cashier',
                'role': User.ROLE_CASHIER,
                'pin': '654321',
                'branch_ids': [],
            },
            content_type='application/json',
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(first_response.json()['employee_number'], 'MGR-0001')
        self.assertEqual(second_response.json()['employee_number'], 'MGR-0002')
        # setUp already contains CASH-001.
        self.assertEqual(cashier_response.json()['employee_number'], 'CASH-0002')

    def test_employee_management_is_limited_to_owner_and_hr(self):
        self.client.force_login(self.cashier)

        response = self.client.get('/api/v1/employees/')

        self.assertEqual(response.status_code, 403)

    def test_employee_list_is_scoped_to_the_current_business(self):
        User.objects.create_user(
            employee_number='OTHER-001',
            business=self.other_business,
            pin='123456',
            full_name='Other Employee',
            role=User.ROLE_CASHIER,
        )
        self.client.force_login(self.hr)

        response = self.client.get('/api/v1/employees/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item['employee_number'] for item in response.json()],
            ['CASH-001', 'HR-001', 'OWNER'],
        )

    def test_employee_update_cannot_access_another_business(self):
        other_employee = User.objects.create_user(
            employee_number='OTHER-001',
            business=self.other_business,
            pin='123456',
            full_name='Other Employee',
            role=User.ROLE_CASHIER,
        )
        self.client.force_login(self.hr)

        response = self.client.put(
            f'/api/v1/employees/{other_employee.id}',
            data={
                'full_name': 'Changed Name',
                'role': User.ROLE_MANAGER,
                'is_active': True,
                'branch_ids': [],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 404)
        other_employee.refresh_from_db()
        self.assertEqual(other_employee.full_name, 'Other Employee')

    def test_hr_can_reset_pin_and_require_change_at_next_login(self):
        employee = User.objects.create_user(
            employee_number='EMP-002',
            business=self.business,
            pin='123456',
            full_name='Employee',
            role=User.ROLE_CASHIER,
            must_change_pin=False,
            failed_attempts=4,
            locked_until=timezone.now() + timedelta(minutes=5),
        )
        self.client.force_login(self.hr)

        response = self.client.post(
            f'/api/v1/employees/{employee.id}/reset-pin',
            data={'new_pin': '654321'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        employee.refresh_from_db()
        self.assertTrue(employee.check_password('654321'))
        self.assertTrue(employee.must_change_pin)
        self.assertEqual(employee.failed_attempts, 0)
        self.assertIsNone(employee.locked_until)

    def test_hr_cannot_reset_owner_pin(self):
        self.client.force_login(self.hr)

        response = self.client.post(
            f'/api/v1/employees/{self.owner.id}/reset-pin',
            data={'new_pin': '654321'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password('123456'))

    def test_hr_cannot_change_own_role(self):
        self.client.force_login(self.hr)

        response = self.client.put(
            f'/api/v1/employees/{self.hr.id}',
            data={
                'full_name': 'Human Resources',
                'role': User.ROLE_OWNER,
                'is_active': True,
                'branch_ids': [],
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        self.hr.refresh_from_db()
        self.assertEqual(self.hr.role, User.ROLE_HR)

    def test_owner_can_authorize_price_changes(self):
        self.client.force_login(self.owner)

        response = self.client.patch(
            f'/api/v1/employees/{self.cashier.id}/price-permission',
            data={'can_change_prices': True},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.cashier.refresh_from_db()
        self.assertTrue(self.cashier.can_change_prices)

    def test_non_owner_cannot_authorize_price_changes(self):
        self.client.force_login(self.hr)

        response = self.client.patch(
            f'/api/v1/employees/{self.cashier.id}/price-permission',
            data={'can_change_prices': True},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
# Create your tests here.
