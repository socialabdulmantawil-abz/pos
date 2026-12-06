from decimal import Decimal
from uuid import UUID

from django.http import HttpRequest
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import Field

from accounts.models import User, UserBranch
from organizations.models import Branch

from .credit import (
    INITIAL_UTANG_LIMIT,
    ON_TIME_LIMIT_INCREASE,
    UTANG_REPAYMENT_OPTIONS,
    UTANG_REPAYMENT_THRESHOLD,
)
from .pricing import (
    PriceNotFoundError,
    ProductUnitNotFoundError,
    quote_checkout_items,
)


router = Router()


class QuoteItemInput(Schema):
    product_unit_id: UUID
    quantity: Decimal = Field(gt=0)


class QuoteInput(Schema):
    branch_id: UUID
    items: list[QuoteItemInput] = Field(min_length=1, max_length=100)


class QuoteLineOutput(Schema):
    product_unit_id: UUID
    sku: str
    product_name: str
    unit_name: str
    quantity: Decimal
    price_tier: str
    unit_price: Decimal
    line_total: Decimal


class QuoteOutput(Schema):
    branch_id: UUID
    lines: list[QuoteLineOutput]
    total: Decimal


class UtangPolicyOutput(Schema):
    initial_limit: Decimal
    repayment_fraction_before_new_utang: Decimal
    limit_increase_after_on_time_full_repayment: Decimal
    repayment_options: list[str]


def _branch_for_quote(request: HttpRequest, branch_id: UUID) -> Branch:
    try:
        branch = Branch.objects.get(
            id=branch_id,
            business_id=request.user.business_id,
            is_active=True,
        )
    except Branch.DoesNotExist as exc:
        raise HttpError(404, 'Branch not found') from exc

    if request.user.role not in (User.ROLE_OWNER, User.ROLE_HR):
        if not UserBranch.objects.filter(
            business_id=request.user.business_id,
            user=request.user,
            branch=branch,
        ).exists():
            raise HttpError(403, 'You are not assigned to this branch')
    return branch


@router.post('/quote', response=QuoteOutput, auth=django_auth)
def quote_checkout(request: HttpRequest, payload: QuoteInput):
    branch = _branch_for_quote(request, payload.branch_id)
    try:
        lines, total = quote_checkout_items(
            request.user.business_id,
            branch.id,
            (
                (item.product_unit_id, item.quantity)
                for item in payload.items
            ),
        )
    except ProductUnitNotFoundError:
        raise HttpError(404, 'Product unit not found')
    except PriceNotFoundError as exc:
        raise HttpError(400, str(exc)) from exc

    return {'branch_id': branch.id, 'lines': lines, 'total': total}


@router.get('/utang-policy', response=UtangPolicyOutput, auth=django_auth)
def get_utang_policy(request: HttpRequest):
    return {
        'initial_limit': INITIAL_UTANG_LIMIT,
        'repayment_fraction_before_new_utang': UTANG_REPAYMENT_THRESHOLD,
        'limit_increase_after_on_time_full_repayment': ON_TIME_LIMIT_INCREASE,
        'repayment_options': UTANG_REPAYMENT_OPTIONS,
    }
