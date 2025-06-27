import uuid
from datetime import datetime
from typing import Self

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import UUID as UUID_
from sqlalchemy.orm import Mapped, mapped_column

from apps.constants import MarketSourceTypes
from core.model_base import Base
from core.utils.mixins import TimeStampMixin


class MarketsOfInterestModel(Base, TimeStampMixin):
    __tablename__ = "markets_of_interest"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_(as_uuid=True),
        default=uuid.uuid4,
        primary_key=True,
        server_default=func.uuid_generate_v4(),
    )
    market_id: Mapped[str] = mapped_column(primary_key=True)
    market_source: Mapped[MarketSourceTypes | None] = mapped_column()
    market_closure: Mapped[datetime | None] = mapped_column()

    @classmethod
    def create(
        cls,
        market_id: str,
        market_source: MarketSourceTypes | None = None,
        market_closure: datetime | None = None,
    ) -> Self:
        """

        :param market_id: Market ID
        :param market_source: Market Source
        :param market_closure: Market Closure
        :return:
        """
        return cls(
            market_id=market_id,
            market_source=market_source,
            market_closure=market_closure,
        )
