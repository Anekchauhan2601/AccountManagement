from datetime import datetime
from uuid import UUID

from core.external_service_client.bettingservice.constants import BetStatusType
from core.utils.schema import BaseModel


class WinnerMarketResponse(BaseModel):
    """
    Response model for Winner
    """

    winner_id: int | None
    winner_name: str | None


class SettledBetsResponse(BaseModel):
    """
    Response model
    """

    bet_id: int
    market_id: str
    status: BetStatusType
    market: WinnerMarketResponse | None

    class Config:
        from_attributes = True


class UserWisePnLMarketResponse(BaseModel):
    """
    Response model for user-specific Profit and Loss (PnL) data in a market.
    """

    market_id: str
    user_market_pnl: float
    user_id: UUID


class B2BEventDetailResponse(BaseModel):
    """
    Response model for event details.
    """

    id: int
    name: str
    status: str | None = None
    open_date: datetime | None = None
    closed_date: datetime | None = None
    time_zone: str | None = None
    sports_id: int | str | None = None
    sports_name: str | None = None
    competition_id: int | str | None = None
    competition_name: str | None = None
