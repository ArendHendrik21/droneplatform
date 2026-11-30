from sqlalchemy import Integer, String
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

    # Billing details: the sender on quotes and invoices (alembic 0017).
    legal_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    address_line: Mapped[str | None] = mapped_column(String(300), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    kvk_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    vat_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    iban: Mapped[str | None] = mapped_column(String(34), nullable=True)
    # Country of UAS operator registration (Reg. 2019/947 art. 14; alembic 0021).
    uas_registration_country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    payment_term_days: Mapped[int] = mapped_column(Integer, nullable=False, default=14, server_default="14")
