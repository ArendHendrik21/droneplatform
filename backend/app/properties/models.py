from geoalchemy2 import Geometry
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Property(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """A field/parcel. Organization-owned, not customer-owned - the same property
    can be referenced by jobs for different customers over time (PROJECT_SPEC.md §5,
    ARCHITECTURE.md §12).
    """

    __tablename__ = "properties"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Operator-registered boundary, distinct from any boundary a given flight's
    # source file happens to report (FLIGHT_DATA_SPEC.md §7). Stored in WGS84;
    # calculations reproject to a per-job UTM CRS (ARCHITECTURE.md §15).
    boundary: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=True
    )
