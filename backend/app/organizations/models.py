from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.organizations.time_zone import DEFAULT_TIME_ZONE
from app.shared.models import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    # IANA zone for local dates and hours in Application records (alembic
    # 0011). Changed only through PATCH /organization by an owner or
    # administrator.
    time_zone: Mapped[str] = mapped_column(
        String(64), nullable=False, default=DEFAULT_TIME_ZONE, server_default=DEFAULT_TIME_ZONE
    )
