from datetime import datetime
from uuid import UUID

from core.utils.schema import BaseModel


class SettledGameResponse(BaseModel):
    game_id: str
    game_name: str | None = None
    user_name: str
    user_id: UUID
    parent_id: UUID
    bettor_name: str | None = None
    client_pnl: float | None = None
    updated_at: datetime
    stake: float
    sub_provider_name: str | None = None
    category: str | None = None


class PaginatedSettledGameResponse(BaseModel):
    items: list[SettledGameResponse]
    total: int
    page: int
    size: int
    pages: int


class MinimalSettledGameResponse(BaseModel):
    user_id: UUID
    parent_id: UUID
    client_pnl: float | None = None
