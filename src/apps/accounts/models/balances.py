import uuid
from datetime import datetime
from decimal import Decimal
from typing import Self
from uuid import UUID

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.model_base import Base
from core.utils.mixins import TimeStampMixin, UUIDPrimaryKeyMixin


class OngoingBetsMarketsBalanceModel(Base, TimeStampMixin, UUIDPrimaryKeyMixin):
    """
    Represents the ongoing bets market balances for a bettor.

    Attributes:
        bettor_id (UUID): The UUID of the bettor's account.
        market_id (str): The ID of the market.
        amount (Decimal): The amount of the bet in the market.
    """

    __tablename__ = "ongoing_bets_markets_balances"
    __table_args__ = (
        UniqueConstraint("bettor_id", "market_id", name="_bettor_market_uc"),
    )

    bettor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.user_id"), index=True)
    market_id: Mapped[str] = mapped_column(
        ForeignKey("markets_of_interest.market_id"), index=True
    )
    amount: Mapped[Decimal] = mapped_column()

    @classmethod
    def create(cls, bettor_id: UUID, market_id: str, amount: Decimal) -> Self:
        """
        Create a new OngoingBetsMarketsBalanceModel instance.

        Args:
            bettor_id (UUID): The UUID of the bettor's account.
            market_id (str): The ID of the market.
            amount (Decimal): The amount of the bet in the market.

        Returns:
            OngoingBetsMarketsBalanceModel: The created instance.
        """
        return cls(
            id=uuid.uuid4(), bettor_id=bettor_id, market_id=market_id, amount=amount
        )


class ManagersDownlineOngoingBetsModel(Base, TimeStampMixin, UUIDPrimaryKeyMixin):
    """
    Represents the ongoing bets for a manager's downline.

    Attributes:
        bettor_id (UUID): The UUID of the bettor's account.
        manager_id (UUID): The UUID of the manager's account.
        market_id (str): The ID of the market.
        amount (Decimal): The amount of the bet in the market.
    """

    __tablename__ = "manager_downline_ongoing_bets"
    __table_args__ = (
        UniqueConstraint(
            "bettor_id", "market_id", "manager_id", name="_manager_bettor_market_uc"
        ),
    )

    bettor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.user_id"), index=True)
    manager_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.user_id"), index=True)
    market_id: Mapped[str] = mapped_column(
        ForeignKey("markets_of_interest.market_id"), index=True
    )
    amount: Mapped[Decimal] = mapped_column()

    @classmethod
    def create(
        cls, bettor_id: UUID, manager_id: UUID, market_id: str, amount: Decimal
    ) -> Self:
        """
        Create a new ManagersDownlineOngoingBetsModel instance.

        Args:
            bettor_id (UUID): The UUID of the bettor's account.
            manager_id (UUID): The UUID of the manager's account.
            market_id (str): The ID of the market.
            amount (Decimal): The amount of the bet in the market.

        Returns:
            ManagersDownlineOngoingBetsModel: The created instance.
        """
        return cls(
            id=uuid.uuid4(),
            bettor_id=bettor_id,
            manager_id=manager_id,
            market_id=market_id,
            amount=amount,
        )


class ReservedBetsBalancesModel(Base, TimeStampMixin, UUIDPrimaryKeyMixin):
    """
    Represents the reserved bets balance for a bettor.

    Attributes:
        bettor_id (UUID): The UUID of the bettor's account.
        market_id (str): The ID of the market.
        reserved_amount (Decimal): The reserved amount for the bet.
        expiration_date (datetime): The expiration date of the reservation.
    """

    __tablename__ = "reserved_bets_balance"

    bettor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.user_id"), index=True)
    market_id: Mapped[str] = mapped_column(
        ForeignKey("markets_of_interest.market_id"), index=True
    )
    reserved_amount: Mapped[Decimal] = mapped_column()
    expiration_date: Mapped[datetime] = mapped_column()

    @classmethod
    def create(
        cls,
        bettor_id: UUID,
        market_id: str,
        reserved_amount: Decimal,
        expiration_date: datetime,
    ) -> Self:
        """
        Create a new ReservedBetsBalancesModel instance.

        Args:
            bettor_id (UUID): The UUID of the bettor's account.
            market_id (str): The ID of the market.
            reserved_amount (Decimal): The reserved amount for the bet.
            expiration_date (datetime): The expiration date of the reservation.

        Returns:
            ReservedBetsBalancesModel: The created instance.
        """
        return cls(
            id=uuid.uuid4(),
            bettor_id=bettor_id,
            market_id=market_id,
            reserved_amount=reserved_amount,
            expiration_date=expiration_date,
        )
