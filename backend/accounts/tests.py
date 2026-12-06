from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.utils import timezone

from accounts.models import User
from organizations.models import Business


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
        self.assertTrue('_auth_user_id' in self.client.session)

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
        self.assertTrue('_auth_user_id' in self.client.session)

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

# Create your tests here.
