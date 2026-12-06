from django.db import models
from django.db.models import Q

from core.models import BusinessModel, TimeStampedUUIDModel


class Business(TimeStampedUUIDModel):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    vat_registered = models.BooleanField(default=False)


class Branch(BusinessModel):
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    address = models.TextField(blank=True)
    is_main = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'code'],
                name='unique_branch_code_per_business',
            ),
            models.UniqueConstraint(
                fields=['business'],
                condition=Q(is_main=True),
                name='one_main_branch_per_business',
            ),
        ]

# Create your models here.
