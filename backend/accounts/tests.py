from django.db import IntegrityError, transaction
from django.test import TestCase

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

# Create your tests here.
