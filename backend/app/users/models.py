import enum
import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class OrganizationRole(enum.StrEnum):
    """Explicit roles (ARCHITECTURE.md §19, SECURITY.md §6). Permission checks
    in application code branch on this enum rather than ad hoc string checks.
    """

    OWNER = "owner"
    ADMINISTRATOR = "administrator"
    OPERATOR = "operator"
    OFFICE_STAFF = "office_staff"
    READ_ONLY_CUSTOMER = "read_only_customer"


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Mirrors the Supabase Auth user by id (JWT `sub`). Rows are created lazily
    on first authenticated request (ARCHITECTURE.md §19) - Supabase Auth remains
    the identity source of truth; this table only carries what the backend needs
    to join against organization membership and audit records.
    """

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)


class OrganizationMember(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    __tablename__ = "organization_members"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[OrganizationRole] = mapped_column(
        pg_enum(OrganizationRole, name="organization_role"), nullable=False
    )
