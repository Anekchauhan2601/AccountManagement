from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Self
from uuid import UUID

from sqlalchemy import DECIMAL, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.model_base import Base
from core.utils.mixins import TimeStampMixin

if TYPE_CHECKING:
    from apps.accounts.models import TransactionModel


class AccountModel(Base, TimeStampMixin):
    """
    Represents user data including financial information.

    Attributes:
        user_id (UUID): The unique identifier for the user.
        base_points (Decimal): The base points associated with the user.
        own_balance (Decimal): The user's own balance.
        downline_balance (Decimal): The balance of the user's downline members.
        profit_and_loss (Decimal): The user's profit and loss.
        currency (str): The currency in which the financial amounts are denominated.
        user_rate (Decimal): The rate associated with the user.
    """

    __tablename__ = "accounts"

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    base_points: Mapped[Decimal] = mapped_column()
    own_balance: Mapped[Decimal] = mapped_column(DECIMAL(20, 2))
    downline_balance: Mapped[Decimal] = mapped_column(DECIMAL(20, 2))
    profit_and_loss: Mapped[Decimal] = mapped_column(DECIMAL(20, 2))
    currency: Mapped[str] = mapped_column(nullable=True)
    user_rate: Mapped[Decimal] = mapped_column(
        DECIMAL(20, 2), nullable=True, index=True
    )
    commission: Mapped[Decimal] = mapped_column(DECIMAL(20, 2), nullable=True)
    loss_limit: Mapped[Decimal] = mapped_column(DECIMAL(20, 2), nullable=True)

    latest_transaction_id: Mapped[UUID] = mapped_column(
        ForeignKey("transactions.id"), nullable=True
    )
    latest_transaction: Mapped["TransactionModel"] = relationship(lazy="noload")
    last_settlement_date: Mapped[datetime] = mapped_column(nullable=True)

    @classmethod
    def create(
        cls,
        user_id: UUID,
        base_points: float = 0,
        own_balance: float = 0,
        currency: str | None = None,
        user_rate: float | None = None,
        commission: float | None = None,
        loss_limit: float | None = None,
    ) -> Self:
        return cls(
            user_id=user_id,
            currency=currency,
            user_rate=user_rate,
            base_points=base_points,
            own_balance=own_balance,
            downline_balance=0,
            profit_and_loss=0,
            commission=commission,
            loss_limit=loss_limit,
        )
