import enum
import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class Property(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """A field/parcel. Organization-owned, not customer-owned - the same property
    can be referenced by jobs for different customers over time (PROJECT_SPEC.md §5,
    ARCHITECTURE.md §12).

    Boundary geometry is not a column here - see PropertyBoundary below. A
    Property is the persistent identity; its boundary is a versioned history
    of geometries attached to that identity (docs/adr/0004-property-boundary.md).
    """

    __tablename__ = "properties"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Annex A item 4 of Regulation (EU) 2023/564: the official parcel (IACS
    # land unit) or the Member State's alternative. Entered once here and
    # inherited by new Application records (alembic 0012). Free text: the
    # identifier format differs per Member State.
    parcel_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Where the land is, as ISO 3166-1/-2 ("IT", "IT-52"): decides which
    # compliance rules apply (alembic 0021; docs/adr/0013).
    location_code: Mapped[str | None] = mapped_column(String(10), nullable=True)


class PropertyBoundarySource(enum.StrEnum):
    """How a given boundary version's geometry was obtained. Not the canonical
    FLIGHT_DATA_SPEC.md §8 DerivationType vocabulary (that classifies scalar
    field values on a Flight) - this classifies the one geometry value a
    PropertyBoundary version carries, using the same underlying concept
    (where did this come from, and is it authoritative or copied).
    """

    DRAWN = "drawn"
    IMPORTED = "imported"
    DERIVED_FROM_FLIGHT = "derived_from_flight"


class PropertyBoundary(UUIDPrimaryKeyMixin, OrganizationOwnedMixin, Base):
    """One immutable version of a Property's boundary (docs/adr/0004-property-boundary.md).

    Editing a boundary never mutates an existing row: it inserts a new
    PropertyBoundary and sets `superseded_at` on the previous current one,
    mirroring ProcessingRun's "new attempt, never mutate" pattern
    (ARCHITECTURE.md §17) - so anything that later pins a calculation or
    report to a specific boundary version stays reproducible even after the
    operator redraws the property (the concern PROJECT_SPEC.md's boundary-
    versioning question raises directly).

    "Current" is `superseded_at IS NULL`, enforced unique per property_id by
    a partial unique index in the migration - never a separate pointer
    column on Property that could drift out of sync.

    No `updated_at`: nothing on an existing row is ever updated except
    `superseded_at`, once, by the service method that creates the next version.
    """

    __tablename__ = "property_boundaries"

    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    geometry: Mapped[object] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=False
    )

    source_type: Mapped[PropertyBoundarySource] = mapped_column(
        pg_enum(PropertyBoundarySource, name="property_boundary_source", create_type=False),
        nullable=False,
    )
    # Set only when source_type = DERIVED_FROM_FLIGHT.
    source_flight_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flights.id", ondelete="SET NULL"), nullable=True
    )

    # area_m2 is always CALCULATED from `geometry` (FLIGHT_DATA_SPEC.md §9 canonical
    # unit m²), using the same UTM-zone-from-centroid CRS selection as flight
    # coverage (app.geospatial.crs.project_for_calculation) - calculation_crs
    # records which one, per ARCHITECTURE.md §15/§14.
    area_m2: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    calculation_method: Mapped[str] = mapped_column(String(200), nullable=False)
    calculation_version: Mapped[int] = mapped_column(Integer, nullable=False)
    calculation_crs: Mapped[str] = mapped_column(String(20), nullable=False)

    # Where an imported boundary came from, when that is an external
    # register: register, edition and the register's own id (alembic 0013).
    source_reference: Mapped[str | None] = mapped_column(String(300), nullable=True)

    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
