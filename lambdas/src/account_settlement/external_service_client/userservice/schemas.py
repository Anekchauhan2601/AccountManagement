from uuid import UUID

from pydantic import BaseModel


class LoginResponse(BaseModel):
    """
    Response model for user login.
    """

    access_token: str
    refresh_token: str
    user_id: UUID
    change_password_required: bool
    is_mfa_verified: bool
    mfa_enabled: bool
