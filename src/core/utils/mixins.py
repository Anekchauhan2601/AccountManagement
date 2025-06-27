from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import func
from sqlalchemy.orm import Mapped, mapped_column


class TimeStampMixin:
    """
    A mixin class to add timestamp fields in a model.
    """

    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        server_default=func.now(),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    deleted_at: Mapped[datetime | None] = mapped_column()


class UUIDPrimaryKeyMixin:
    """
    A mixin class to add uuid primary key in a model.
    """

    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)


class AuditLogFieldsMixin:
    """
    A mixin class to add created_by, deleted_by and updated_by fields in a model for audit purpose.
    """

    created_by_id: Mapped[UUID] = mapped_column()
    deleted_by_id: Mapped[UUID | None] = mapped_column()
    updated_by_id: Mapped[UUID | None] = mapped_column()
