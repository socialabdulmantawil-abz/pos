import re
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone
from django.utils.crypto import salted_hmac

from catalog.discounts import (
    BNPC_WEEKLY_DISCOUNT_LIMIT,
    BNPC_WEEKLY_SPEND_LIMIT,
)


PHILIPPINE_TIME_ZONE = ZoneInfo('Asia/Manila')


def discount_beneficiary_identity(identifier: str) -> tuple[str, str]:
    normalized = re.sub(r'[^A-Z0-9]', '', identifier.upper())
    if len(normalized) < 4:
        raise ValueError('Discount ID must contain at least four letters or digits')
    key = salted_hmac(
        'sales.discount-beneficiary.v1',
        normalized,
        secret=settings.DISCOUNT_ID_HASH_KEY,
        algorithm='sha256',
    ).hexdigest()
    return key, normalized[-4:]


def bnpc_week_start(sold_at):
    local_date = timezone.localtime(
        sold_at,
        timezone=PHILIPPINE_TIME_ZONE,
    ).date()
    return local_date - timedelta(days=local_date.weekday())
