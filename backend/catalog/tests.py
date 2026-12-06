from django.db import IntegrityError, transaction
from django.test import TestCase

from catalog.models import Category, Product
from organizations.models import Business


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

# Create your tests here.
