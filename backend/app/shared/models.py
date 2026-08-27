import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def pg_enum[E: enum.Enum](enum_cls: type[E], *, name: str, **kwargs: object) -> Enum:
    """Native Postgres enum bound by member value, not name (SQLAlchemy's
    default) - our StrEnum members use lowercase values while native_enum
    types created by migrations only contain those lowercase values.
    """
    return Enum(
        enum_cls,
        name=name,
        native_enum=True,
        values_callable=lambda cls: [member.value for member in cls],
        **kwargs,
    )


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class OrganizationOwnedMixin:
    """Every organization-owned table carries this from its first migration
    (ARCHITECTURE.md §13) - there is no single-tenant phase to retrofit later.
    Each subclass gets its own `organization_id` column via SQLAlchemy's
    declarative mixin column-copying behavior.
    """

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
