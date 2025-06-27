import uuid
from datetime import datetime
from decimal import Decimal
from typing import Self
from uuid import UUID

from sqlalchemy import DECIMAL, func
from sqlalchemy.dialects.postgresql import UUID as UUID_
from sqlalchemy.orm import Mapped, mapped_column

from apps.accounts.types import TransactionType, Type
from core.model_base import Base
from core.utils.mixins import TimeStampMixin


class TransactionModel(Base, TimeStampMixin):
    """
    SQLAlchemy model for transactions.

    Attributes:
        from_user_id (UUID): The ID of the user initiating the transaction.
        from_user_previous_balance (Decimal): The previous balance of the user initiating the transaction.
        from_user_after_balance (Decimal): The balance of the user initiating the transaction after the transaction.
        to_user_id (UUID): The ID of the user receiving the transaction.
        to_user_previous_balance (Decimal): The previous balance of the user receiving the transaction.
        to_user_after_balance (Decimal): The balance of the user receiving the transaction after the transaction.
        comments (str): Additional comments or description of the transaction.
        amount (Decimal): The amount involved in the transaction.
        type (TransactionType): The type of the transaction (e.g., debit or credit).
    """

    __tablename__ = "transactions"

    id: Mapped[UUID] = mapped_column(
        UUID_(as_uuid=True),
        default=uuid.uuid4,
        primary_key=True,
        server_default=func.uuid_generate_v4(),
    )
    from_user_id: Mapped[UUID | None] = mapped_column(index=True)
    from_user_previous_balance: Mapped[Decimal | None] = mapped_column()
    from_user_after_balance: Mapped[Decimal | None] = mapped_column()

    to_user_id: Mapped[UUID | None] = mapped_column(index=True)
    to_user_previous_balance: Mapped[Decimal | None] = mapped_column()
    to_user_after_balance: Mapped[Decimal | None] = mapped_column()

    action_by: Mapped[UUID | None] = mapped_column()
    comments: Mapped[str] = mapped_column()
    amount: Mapped[Decimal] = mapped_column(DECIMAL(20, 2))
    type: Mapped[TransactionType] = mapped_column(index=True)
    ref_id: Mapped[str] = mapped_column(nullable=True)
    result: Mapped[str] = mapped_column(nullable=True)
    transaction_type: Mapped[Type] = mapped_column(nullable=True, index=True)
    market_id: Mapped[str] = mapped_column(nullable=True)
    placed_at: Mapped[datetime | None] = mapped_column()

    @classmethod
    def create(
        cls,
        to_user_id: UUID,
        to_user_previous_balance: float,
        to_user_after_balance: float,
        amount: float,
        type: TransactionType,
        comments: str,
        ref_id: str,
        action_by: UUID | None = None,
        from_user_id: UUID | None = None,
        from_user_previous_balance: float | None = None,
        from_user_after_balance: float | None = None,
        result: str | None = None,
        transaction_type: Type | None = None,
        market_id: str | None = None,
        placed_at: datetime | None = None,
    ) -> Self:
        return cls(
            id=uuid.uuid4(),
            from_user_id=from_user_id,
            from_user_previous_balance=from_user_previous_balance,
            from_user_after_balance=from_user_after_balance,
            to_user_id=to_user_id,
            to_user_previous_balance=to_user_previous_balance,
            to_user_after_balance=to_user_after_balance,
            amount=amount,
            type=type,
            comments=comments,
            action_by=action_by,
            ref_id=ref_id,
            result=result,
            transaction_type=transaction_type,
            market_id=market_id,
            placed_at=placed_at,
        )
