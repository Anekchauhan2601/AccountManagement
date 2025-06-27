import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Self
from uuid import UUID

from sqlalchemy import ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID as UUID_
from sqlalchemy.orm import Mapped, mapped_column

from core.model_base import Base
from core.utils.mixins import TimeStampMixin


class AccountsCommissionsModel(Base, TimeStampMixin):
    __tablename__ = "accounts_commissions"

    id: Mapped[UUID] = mapped_column(
        UUID_(as_uuid=True),
        default=uuid.uuid4,
        primary_key=True,
        server_default=func.uuid_generate_v4(),
    )
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.user_id"), index=True)
    market_id: Mapped[str] = mapped_column(index=True)
    commission_amount: Mapped[Decimal] = mapped_column()
    commission_settlement_date: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        server_default=func.now(),
    )

    @classmethod
    def create(
        cls, account_id: UUID, market_id: str, commission_amount: Decimal
    ) -> Self:
        return cls(
            id=uuid.uuid4(),
            account_id=account_id,
            market_id=market_id,
            commission_amount=commission_amount,
        )
