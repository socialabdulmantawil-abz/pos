from django.test import TestCase

from django.test import Client

from accounts.models import User, UserBranch
from organizations.models import Branch, Business


class BranchAPITests(TestCase):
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
        self.assigned_branch = Branch.objects.create(
            business=self.business,
            code='MAIN',
            name='Main branch',
            is_main=True,
        )
        UserBranch.objects.create(
            business=self.business,
            user=self.cashier,
            branch=self.assigned_branch,
        )
        self.other_branch = Branch.objects.create(
            business=self.other_business,
            code='MAIN',
            name='Other main branch',
            is_main=True,
        )

    def test_owner_can_create_branch_for_own_business(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            '/api/v1/branches/',
            data={
                'code': 'NORTH',
                'name': 'North branch',
                'address': 'North Road',
                'is_main': False,
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        branch = Branch.objects.get(code='NORTH')
        self.assertEqual(branch.business, self.business)

    def test_only_owner_can_manage_branches(self):
        self.client.force_login(self.hr)

        response = self.client.post(
            '/api/v1/branches/',
            data={'code': 'NORTH', 'name': 'North branch'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)

    def test_branch_creation_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        payload = {
            'code': 'NORTH',
            'name': 'North branch',
            'address': '',
            'is_main': False,
        }

        response = client.post(
            '/api/v1/branches/',
            data=payload,
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        csrf_token = client.get('/api/v1/auth/csrf').json()['csrf_token']
        response = client.post(
            '/api/v1/branches/',
            data=payload,
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, 200)

    def test_branch_list_is_limited_to_business_and_assignments(self):
        self.client.force_login(self.cashier)

        response = self.client.get('/api/v1/branches/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [branch['id'] for branch in response.json()],
            [str(self.assigned_branch.id)],
        )
        self.assertNotIn(str(self.other_branch.id), response.content.decode())

    def test_employee_administrators_can_see_all_branches_in_their_business(self):
        self.client.force_login(self.hr)

        response = self.client.get('/api/v1/branches/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]['id'], str(self.assigned_branch.id))

    def test_branch_update_cannot_access_another_business(self):
        self.client.force_login(self.owner)

        response = self.client.put(
            f'/api/v1/branches/{self.other_branch.id}',
            data={
                'code': 'CHANGED',
                'name': 'Changed branch',
                'address': '',
                'is_main': False,
                'is_active': True,
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 404)
        self.other_branch.refresh_from_db()
        self.assertEqual(self.other_branch.code, 'MAIN')
