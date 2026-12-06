import uuid

from django.db import models


class TimeStampedUUIDModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class BusinessModel(TimeStampedUUIDModel):
    business = models.ForeignKey(
        'organizations.Business',
        on_delete=models.PROTECT,
        related_name='%(class)s_records',
    )

    class Meta:
        abstract = True


class AuditLog(BusinessModel):
    user = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    branch = models.ForeignKey(
        'organizations.Branch',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    action = models.CharField(max_length=100)
    table_name = models.CharField(max_length=100)
    record_id = models.UUIDField()
    changes = models.JSONField(default=dict)

# Create your models here.
