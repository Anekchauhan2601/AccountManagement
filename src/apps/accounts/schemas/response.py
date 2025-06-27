from datetime import datetime
from decimal import Decimal
from typing import Any, List
from uuid import UUID

from core.utils.schema import BaseModel


class UserAccountResponse(BaseModel):
    """
    Response model contains name of the user
    """

    id: UUID
    username: str
    role: str | None = None

    class Config:
        from_attributes = True


class RelatedUserAccountResponse(UserAccountResponse):
    """
    Response model contains name of the user
    """

    is_active: bool
    deposit_withdrawal_lock: bool | None
    is_suspend: bool | None
    bet_lock: bool | None
    has_special_user_rate: bool | None = None
    is_login_locked: bool | None = None

    class Config:
        from_attributes = True


class BankingUserAccountResponse(UserAccountResponse):
    """
    Response model contains name of the user
    """

    deposit_withdrawal_lock: bool | None

    class Config:
        from_attributes = True


class AccountResponse(BaseModel):
    """
    Response model for account service
    """

    user: BankingUserAccountResponse | UserAccountResponse
    base_points: float | None = None
    own_balance: float | None = None
    downline_balance: float | None = None
    profit_and_loss: float | None = None
    exposure: float | None = None
    comments: str | None = None
    updated_at: datetime | None = None
    currency: str | None = None
    user_rate: float | None = None
    last_settlement_date: datetime | None = None
    transaction_id: UUID | None = None
    own_profit_and_loss: float | None = None

    class Config:
        from_attributes = True


class RelatedAccountResponse(BaseModel):
    """
    Response model for related account service
    """

    user: RelatedUserAccountResponse
    base_points: float | None = None
    own_balance: float | None = None
    downline_balance: float | None = None
    profit_and_loss: float | None = None
    exposure: float | None = None
    currency: str | None = None
    user_rate: float | None = None

    class Config:
        from_attributes = True


class CheckBetPlacedResponse(BaseModel):
    """
    Response model for checking if a bet has been placed.
    """

    permitted: bool
    message: str | None = None

    class Config:
        from_attributes = True


class UsersAccountResponse(BaseModel):
    """
    Response model for account service
    """

    id: UUID
    name: str


class AccountStatementResponse(BaseModel):
    """
    Response model for account statement service
    """

    date: datetime
    comments: str
    credit: float
    debit: float
    balance: float | None = None
    from_to: str
    ref_id: str | None


class OwnAccountStatementResponse(BaseModel):
    """
    Response model for account statement service
    """

    date: datetime
    comments: str
    credit: float
    debit: float
    balance: float | None = None
    from_to: str
    ref_id: str | None


class DownlineAccountStatementResponse(BaseModel):
    """
    Response model for account statement service for downline accounts
    """

    date: datetime
    comments: str
    credit: float
    debit: float
    balance: float | None = None
    from_to: str
    ref_id: str | None


class BettorAccountStatementResponse(BaseModel):
    """
    Response model for account statement service
    """

    no: int
    name: str | None = None
    comments: str
    settled_date: datetime
    credit: float
    debit: float
    balance: float
    result: str | None = None
    from_to: str | None = None
    market_id: str | None = None
    placed_date_time: datetime | None = None
    transaction_type: str | None = None


class PaginatedResponse(BaseModel):
    """
    Response model for account service
    """

    items: List[Any]
    total: int
    page: int
    size: int
    pages: int


class TotalCalculation(BaseModel):
    """
    Response model for account service for sum calculation
    """

    total_base_points: float | None = None
    total_own_balance: float | None = None
    total_pnl: float | None = None
    total_exposure: float | None = None
    total_downline_balance: float | None = None
    total_own_pnl: float | None = None


class PaginatedAccountResponse(BaseModel):
    """
    Response model for account service
    """

    items: List[AccountResponse]
    total: int
    page: int
    size: int
    pages: int
    total_calculations: TotalCalculation | None = None


class PaginatedBankingAccountResponse(BaseModel):
    """
    Response model for account service
    """

    items: List[AccountResponse]
    total: int
    page: int
    size: int
    pages: int
    total_calculations: TotalCalculation | None = None


class PaginatedRelatedAccountResponse(BaseModel):
    """
    Response model for account service
    """

    items: List[RelatedAccountResponse]
    total: int
    page: int
    size: int
    pages: int
    total_calculations: TotalCalculation | None = None


class DownlineUserAccountResponse(UserAccountResponse):
    is_active: bool
    deposit_withdrawal_lock: bool | None
    is_suspend: bool | None
    bet_lock: bool | None
    has_child: bool | None = None
    has_special_user_rate: bool | None = None

    class Config:
        from_attributes = True


class DownlineAccountResponse(BaseModel):
    """
    Response model for related account service
    """

    user: DownlineUserAccountResponse
    base_points: float | None = None
    own_balance: float | None = None
    downline_balance: float | None = None
    profit_and_loss: float | None = None
    exposure: float | None = None
    currency: str | None = None
    user_rate: float | None = None

    class Config:
        from_attributes = True


class PaginatedDownlineAccountResponse(BaseModel):
    """
    Response model for account service
    """

    items: List[DownlineAccountResponse]
    total: int
    page: int
    size: int
    pages: int
    total_calculations: TotalCalculation | None = None


class AccountDetailsResponse(BaseModel):
    """
    Response model for account details
    """

    loss_limit: float | None
    exposure: float | None
    commission: float | None


class AvailableBalanceResponse(BaseModel):
    """
    Response model for available balance
    """

    available_balance: float | str = None
    base_points: float = None


class CreditHistoryResponse(BaseModel):
    """
    Response model for credit history
    """

    super_user: str
    user: str
    transfer_from: str
    amount: float
    date: str
    currency: str | None = None


class CasinoBalanceUpdateResponse(BaseModel):
    """
    Response model representation for Casino balance update response
    """

    transaction_id: str
    available_balance: float


class AccountBettorUserResponse(BaseModel):
    """
    Response model representing a bettor account with related user and parent details.
    """

    username: str
    user_id: str | None = None
    parent_username: str | None = None
    parent_key: str | None = None
    user_market_pnl: float
    commission: float
    final_pnl: float


class MarketTotalPnLResponse(BaseModel):
    """
    Response model representing market-wise profit and loss (PnL) details.
    """

    market_id: str
    market_name: str
    user_market_pnl: float
    settled_date: datetime | None = None
    start_date: datetime | None = None
    result: str | None = None
    commission: float
    final_pnl: float | None = None


class SportsTotalPnLResponse(BaseModel):
    sports_id: int | None = None
    sports_name: str | None = None
    total_own_book: Decimal
    total_client_book: Decimal
    source: str


class TotalSportsTabResponse(BaseModel):
    items: list[SportsTotalPnLResponse]
    total_all_own_book: Decimal
    total_all_client_book: Decimal


class PaginatedMarketTotalPnLResponse(BaseModel):
    """
    Paginated response model for market-wise PnL details.
    """

    items: list[MarketTotalPnLResponse]
    total: int
    page: int
    size: int
    pages: int


class AllDownlineUserAccountResponse(UserAccountResponse):
    """
    Response model contains details of the user
    """

    is_active: bool
    deposit_withdrawal_lock: bool | None
    is_suspend: bool | None
    bet_lock: bool | None
    parent_username: str | None = None
    parent_key: str | None = None


class AccountAllDownlineUserResponse(BaseModel):
    """
    Model representing the response for an individual downline user's account details.
    """

    user: AllDownlineUserAccountResponse
    user_rate: float | None = None
    currency: str | None = None
    base_points: float | None = None
    own_balance: float | None = None
    downline_balance: float | None = None
    profit_and_loss: float | None = None
    exposure: float | None = None


class PaginatedAccountAllDownlineUserResponse(BaseModel):
    """
    Response model for account service
    """

    items: List[AccountAllDownlineUserResponse]
    total: int
    page: int
    size: int
    pages: int
    total_calculations: TotalCalculation | None = None


class BetModelTickerListResponse(BaseModel):
    user_name: str
    user_id: UUID
    market_name: str | None = None
    betting_type: str
    runner: str
    bet_id: int
    price: float
    stake: float
    expected_profit: float
    side: str
    status: str | None
    bet_request_send_from_client: datetime | None = None
    market_id: str | int

    class Config:
        from_attributes = True


class ClientBookResponse(BaseModel):
    """
    Response model for client book
    """

    runner_id: int
    market_id: str
    client_book: float

    class Config:
        from_attributes = True


class UserClientBookResponse(BaseModel):
    """
    Response model for user client book
    """

    user_id: UUID
    username: str
    client_books: dict

    class Config:
        from_attributes = True


class PaginatedUserClientBookResponse(BaseModel):
    """
    Response model for paginated user client book
    """

    items: List[UserClientBookResponse]
    total: int
    page: int
    size: int
    pages: int


class TotalOwnBookResponse(BaseModel):
    """
    Response model for total client book
    """

    runner_name: str
    total_own_book: Decimal

    class Config:
        from_attributes = True


class TotalClientBookResponse(BaseModel):
    """
    Response model for total client book
    """

    runner_name: str
    total_client_book: Decimal

    class Config:
        from_attributes = True


class AccountUserRateResponse(BaseModel):
    user_id: UUID
    user_rate: Decimal | None = None


class SettledGameResponse(BaseModel):
    game_id: str
    game_name: str | None = None
    user_name: str
    user_id: UUID
    client_pnl: float | None = None
    own_pnl: float | None = None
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


class TotalCasinoPNLResponse(BaseModel):
    total_own_pnl: float
    total_client_pnl: float
