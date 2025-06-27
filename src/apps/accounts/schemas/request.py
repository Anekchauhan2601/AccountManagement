from datetime import datetime
from decimal import Decimal
from typing import List, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from apps.accounts.exceptions import (
    AmountGreaterThanZero,
    InvalidCasinoBalanceUpdate,
    InvalidTransactionCode,
    InvalidUserRate,
)
from apps.accounts.utils import check_decimal_places
from apps.constants import CasinoRequestType, MarketSourceTypes
from core.types import RoleType
from core.utils.schema import BaseModel


class CreateAccountRequest(BaseModel):
    """
    Request model for creating a new account.
    """

    user_id: UUID
    role: RoleType
    currency: str | None = None
    user_rate: float | None = None
    loss_limit: float | None = None


class UpdateAccountRequest(BaseModel):
    """
    Represents the request body schema for updating an account.
    """

    currency: str
    user_rate: float


class AllocateBasePointsRequest(BaseModel):
    """
    Request model for allocating base points.
    """

    amount: float = Field(ge=0)


class AccountTransactionRequest(BaseModel):
    to_account: UUID
    amount: float
    current_profit_and_loss: float | None = None
    comments: str | None = None

    @field_validator("amount")
    @classmethod
    def amount_validator(cls, value: float) -> float:
        if value == 0:
            raise AmountGreaterThanZero
        check_decimal_places(value)
        return value


class TransactionRequest(BaseModel):
    transaction_code: int
    accounts: List[AccountTransactionRequest] | None = None

    @field_validator("transaction_code")
    @classmethod
    def check_transaction_code(cls, v: int) -> int:
        if v > 999999 or v < 100000:
            raise InvalidTransactionCode
        return v


class BasePointRequest(BaseModel):
    transaction_code: int
    to_account: UUID | None = None
    amount: float | None = None
    remarks: str | None = None

    @field_validator("transaction_code")
    @classmethod
    def check_transaction_code(cls, v: int) -> int:
        if v > 999999 or v < 100000:
            raise InvalidTransactionCode
        return v

    @field_validator("amount")
    @classmethod
    def amount_validator(cls, value: float) -> float:
        if value == 0:
            raise AmountGreaterThanZero
        check_decimal_places(value)
        return value


class UpdateCommentRequest(BaseModel):
    comments: str | None = None
    is_comment_remove: bool | None = False
    to_account_id: UUID | None = None


class BetIDsAmountsRequest(BaseModel):
    bet_id: int
    amount: Decimal = Field(ge=0)
    market_id: str
    market_source: MarketSourceTypes | None
    runner_id: int
    total_exposure: Decimal = Field(ge=0)


class MissingBetRequest(BaseModel):
    bets_ids_amounts: List[BetIDsAmountsRequest]


class ManagersExposureRequest(BaseModel):
    bettor_id: UUID
    market_id: str
    amount: Decimal = Field(alias="total_exposure", ge=0)


class MissingManagersExposureRequest(BaseModel):
    missing_manager_exposures: List[ManagersExposureRequest]


class UserRateRequest(BaseModel):
    transaction_code: int
    user_rate: float

    @field_validator("transaction_code")
    @classmethod
    def check_transaction_code(cls, v: int) -> int:
        if v > 999999 or v < 100000:
            raise InvalidTransactionCode
        return v

    @field_validator("user_rate")
    @classmethod
    def check_user_rate(cls, v: float) -> float:
        if round(v, 2) != v:
            raise InvalidUserRate
        return v


class CasinoBalanceUpdateRequest(BaseModel):
    """
    Model representation for Casino balance update request
    """

    request_type: CasinoRequestType
    amount: float = Field(
        ...,
        description="Amount to be debited or credited, the value can be negative or positive",
    )
    transaction_ref: str
    parent_account_id: str
    transaction_comment: str
    placed_at: datetime | None = None

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        if not self.transaction_ref:
            raise InvalidCasinoBalanceUpdate
        bet_request_or_result = self.request_type in (
            CasinoRequestType.BET_REQUEST,
            CasinoRequestType.RESULT_REQUEST,
        )
        if bet_request_or_result and self.amount < 0:
            raise InvalidCasinoBalanceUpdate

        return self


class AccountUserRateRequest(BaseModel):
    user_ids: list[UUID]
