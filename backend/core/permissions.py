from typing import Protocol

from ninja.errors import HttpError


class RoleUser(Protocol):
    role: str


def require_roles(user: RoleUser, *roles: str) -> None:
    if user.role not in roles:
        raise HttpError(403, 'You do not have permission to perform this action')
