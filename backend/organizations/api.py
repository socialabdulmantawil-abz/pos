from uuid import UUID

from django.http import HttpRequest
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import Field

from accounts.models import User, UserBranch
from core.permissions import require_roles
from core.security import require_csrf_token
from organizations.models import Branch


router = Router()


class BranchCreateInput(Schema):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=200)
    address: str = ''
    is_main: bool = False


class BranchUpdateInput(Schema):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=200)
    address: str = ''
    is_main: bool
    is_active: bool


class BranchOutput(Schema):
    id: UUID
    code: str
    name: str
    address: str
    is_main: bool
    is_active: bool


def _branch_for_business(branch_id: UUID, business_id: UUID) -> Branch:
    try:
        return Branch.objects.get(id=branch_id, business_id=business_id)
    except Branch.DoesNotExist as exc:
        raise HttpError(404, 'Branch not found') from exc


@router.get('/', response=list[BranchOutput], auth=django_auth)
def list_branches(request: HttpRequest):
    branches = Branch.objects.filter(business_id=request.user.business_id)
    if request.user.role not in (User.ROLE_OWNER, User.ROLE_HR):
        assigned_branch_ids = UserBranch.objects.filter(
            user=request.user,
            business_id=request.user.business_id,
            branch__is_active=True,
        ).values_list('branch_id', flat=True)
        branches = branches.filter(id__in=assigned_branch_ids)
    return branches.order_by('code')


@router.get('', response=list[BranchOutput], auth=django_auth)
def list_branches_without_slash(request: HttpRequest):
    return list_branches(request)


@router.post('/', response=BranchOutput, auth=django_auth)
def create_branch(request: HttpRequest, payload: BranchCreateInput):
    require_csrf_token(request)
    require_roles(request.user, User.ROLE_OWNER)
    business = request.user.business

    if Branch.objects.filter(business=business, code=payload.code).exists():
        raise HttpError(409, 'Branch code already exists')
    if payload.is_main and Branch.objects.filter(business=business, is_main=True).exists():
        raise HttpError(409, 'A main branch already exists')

    return Branch.objects.create(
        business=business,
        code=payload.code,
        name=payload.name,
        address=payload.address,
        is_main=payload.is_main,
    )


@router.put('/{branch_id}', response=BranchOutput, auth=django_auth)
def update_branch(
    request: HttpRequest,
    branch_id: UUID,
    payload: BranchUpdateInput,
):
    require_csrf_token(request)
    require_roles(request.user, User.ROLE_OWNER)
    branch = _branch_for_business(branch_id, request.user.business_id)

    if Branch.objects.filter(
        business_id=request.user.business_id,
        code=payload.code,
    ).exclude(id=branch.id).exists():
        raise HttpError(409, 'Branch code already exists')
    if payload.is_main and Branch.objects.filter(
        business_id=request.user.business_id,
        is_main=True,
    ).exclude(id=branch.id).exists():
        raise HttpError(409, 'A main branch already exists')

    branch.code = payload.code
    branch.name = payload.name
    branch.address = payload.address
    branch.is_main = payload.is_main
    branch.is_active = payload.is_active
    branch.save(
        update_fields=['code', 'name', 'address', 'is_main', 'is_active', 'updated_at']
    )
    return branch
