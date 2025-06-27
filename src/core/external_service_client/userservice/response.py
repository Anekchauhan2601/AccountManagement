from uuid import UUID

from core.types import RoleType
from core.utils.schema import BaseModel


class Permissions(BaseModel):
    """
    Permission request/response model.

    User permission array that are to be assigned to the creating user.
    """

    DOWNLINE: list[str] | None
    INDIVIDUAL: list[str] | None
    READ_ONLY: list[str] | None


class BaseUser(BaseModel):
    """
    Base user response model.
    Used to show the nested parent user details in the user object.
    """

    id: UUID
    username: str
    name: str
    role: str

    class Config:
        from_attributes = True


class BaseWhitelabel(BaseModel):
    """
    Base model representing a whitelabel.
    """

    id: UUID | None
    name: str | None


class UserPermissionResponse(BaseModel):
    """
    Response model for user permissions.
    """

    company_permissions: Permissions
    default_permissions: Permissions
    transferable_permissions: Permissions


class BaseUserResponse(BaseModel):
    """
    Response model containing information about a user.
    """

    id: UUID
    username: str
    name: str
    role: RoleType
    transaction_code: int
    mfa_enabled: bool
    change_password_required: bool
    is_active: bool
    login_attempts: int
    is_mfa_verified: bool
    is_login_locked: bool
    is_suspend: bool | None
    bet_lock: bool | None
    deposit_withdrawal_lock: bool | None
    parent_user: BaseUser | None
    whitelabel: list[BaseWhitelabel]
    can_create_roles: list[str]
    permissions: UserPermissionResponse
    has_special_user_rate: bool | None = None


class UserResponse(BaseModel):
    """
    Response model contains name of the user
    """

    id: UUID
    username: str
    name: str
    role: str | None = None

    class Config:
        from_attributes = True


class UsernameResponse(BaseModel):
    """
    Base user response model.
    """

    id: UUID
    username: str
    downline_bettors: list[UUID]
