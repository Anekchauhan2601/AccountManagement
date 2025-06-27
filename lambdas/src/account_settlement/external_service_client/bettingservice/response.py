from datetime import datetime

from external_service_client.bettingservice.constants import BetSideType
from pydantic import BaseModel


class MarketBetResponse(BaseModel):
    market_name: str
    sport_name: str | None
    event_name: str
    market_start_time: str
    total_bets: int
    total_win: float
    winner_name: str | None
    market_type: str


class SelectionIdResponse(BaseModel):
    selection_id: int | None = None
    bet_id: int
    stake: float
    price: float
    side: BetSideType
    expected_liability: float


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
