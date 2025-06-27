import uuid
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from apps.constants import MarketSourceTypes
from core.model_base import Base
from core.utils.mixins import TimeStampMixin, UUIDPrimaryKeyMixin


class AccountBetsModel(Base, TimeStampMixin, UUIDPrimaryKeyMixin):
    __tablename__ = "account_bets"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.user_id"), index=True)
    bet_id: Mapped[int] = mapped_column()
    market_id: Mapped[str] = mapped_column(index=True)
    runner_id: Mapped[int] = mapped_column(nullable=True, index=True)
    amount: Mapped[Decimal] = mapped_column()
    is_bet_placed: Mapped[bool] = mapped_column()
    is_bet_settled: Mapped[bool] = mapped_column()
    is_commission_calculated: Mapped[bool] = mapped_column()
    is_bettor_books_updated: Mapped[bool] = mapped_column(nullable=True)
    is_manager_books_updated: Mapped[bool] = mapped_column(nullable=True)
    market_source: Mapped[MarketSourceTypes] = mapped_column(nullable=True)

    @classmethod
    def create(
        cls,
        user_id: UUID,
        bet_id: int,
        market_id: str,
        amount: Decimal,
        market_source: MarketSourceTypes | None,
        runner_id: int | None = None,
        is_bet_placed: bool = False,
        is_bet_settled: bool = False,
        is_commission_calculated: bool = False,
        is_bettor_books_updated: bool = False,
        is_manager_books_updated: bool = False,
    ):
        return cls(
            id=uuid.uuid4(),
            user_id=user_id,
            bet_id=bet_id,
            amount=amount,
            market_id=market_id,
            runner_id=runner_id,
            is_bet_placed=is_bet_placed,
            is_bet_settled=is_bet_settled,
            is_commission_calculated=is_commission_calculated,
            is_bettor_books_updated=is_bettor_books_updated,
            is_manager_books_updated=is_manager_books_updated,
            market_source=market_source,
        )


class AccountBooksModel(Base, TimeStampMixin, UUIDPrimaryKeyMixin):
    __tablename__ = "account_books"

    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.user_id"), index=True)
    runner_id: Mapped[int] = mapped_column(index=True)
    own_book: Mapped[Decimal] = mapped_column()
    client_book: Mapped[Decimal] = mapped_column()
    market_id: Mapped[str] = mapped_column(nullable=True, index=True)
    sports_id: Mapped[int] = mapped_column(nullable=True)
    betting_type: Mapped[str] = mapped_column(nullable=True)

    @classmethod
    def create(
        cls,
        account_id: UUID,
        runner_id: int,
        own_book: int | None = None,
        client_book: int | None = None,
        market_id: str | None = None,
        sports_id: int | None = None,
        betting_type: str | None = None,
    ):
        return cls(
            id=uuid.uuid4(),
            account_id=account_id,
            runner_id=runner_id,
            own_book=own_book,
            client_book=client_book,
            market_id=market_id,
            sports_id=sports_id,
            betting_type=betting_type,
        )


class LiveAccountBookModel(Base, TimeStampMixin, UUIDPrimaryKeyMixin):
    __tablename__ = "live_account_books"

    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.user_id"), index=True)
    runner_id: Mapped[int] = mapped_column(index=True)
    own_book: Mapped[Decimal] = mapped_column()
    client_book: Mapped[Decimal] = mapped_column()
    market_id: Mapped[str] = mapped_column(nullable=True, index=True)

    @classmethod
    def create(
        cls,
        account_id: UUID,
        runner_id: int,
        own_book: Decimal,
        client_book: Decimal,
        market_id: str,
    ):
        return cls(
            id=uuid.uuid4(),
            account_id=account_id,
            runner_id=runner_id,
            own_book=own_book,
            client_book=client_book,
            market_id=market_id,
        )
