"""Property boundary creation (docs/adr/0004-property-boundary.md). Every
boundary change goes through create_boundary_version - never a direct
INSERT/UPDATE elsewhere - so "new version, never mutate" and area
calculation stay consistent regardless of source_type.
"""

import uuid
from datetime import UTC, datetime

from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.geometry.base import BaseGeometry
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.geospatial.crs import project_for_calculation
from app.properties.models import PropertyBoundary, PropertyBoundarySource

CALCULATION_METHOD = "geometry_area"
CALCULATION_VERSION = 1


class InvalidBoundaryGeometryError(ValueError):
    pass


def parse_boundary_geometry(geometry: dict) -> BaseGeometry:
    """Parse+validate a GeoJSON geometry dict as a boundary. Polygon is
    accepted and normalized to MultiPolygon (the storage/decision type,
    ADR 0004 §2) - a single polygon is a valid MultiPolygon of one member.
    """
    try:
        parsed = shape(geometry)
    except (ValueError, TypeError, KeyError) as exc:
        raise InvalidBoundaryGeometryError(f"Could not parse geometry: {exc}") from exc

    if isinstance(parsed, Polygon):
        parsed = MultiPolygon([parsed])
    if not isinstance(parsed, MultiPolygon):
        raise InvalidBoundaryGeometryError(
            f"Boundary geometry must be a Polygon or MultiPolygon, got {parsed.geom_type}"
        )
    if not parsed.is_valid:
        raise InvalidBoundaryGeometryError("Boundary geometry is not a valid polygon (self-intersecting?)")
    if parsed.is_empty:
        raise InvalidBoundaryGeometryError("Boundary geometry is empty")

    return parsed


async def create_boundary_version(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    property_id: uuid.UUID,
    geometry_wgs84: BaseGeometry,
    source_type: PropertyBoundarySource,
    created_by_user_id: uuid.UUID | None,
    source_flight_id: uuid.UUID | None = None,
    source_reference: str | None = None,
) -> PropertyBoundary:
    """Supersede the current boundary version (if any) and insert the next one.

    Never updates an existing version's geometry (ADR 0004 §3) - a "new"
    boundary is always a new row, so anything that later pins to a specific
    PropertyBoundary.id stays reproducible.
    """
    current = (
        await session.execute(
            select(PropertyBoundary).where(
                PropertyBoundary.property_id == property_id,
                PropertyBoundary.superseded_at.is_(None),
            )
        )
    ).scalar_one_or_none()

    next_version = 1
    if current is not None:
        next_version = current.version + 1
        current.superseded_at = datetime.now(UTC)

    projected, calc_epsg = project_for_calculation(geometry_wgs84)

    boundary = PropertyBoundary(
        organization_id=organization_id,
        property_id=property_id,
        version=next_version,
        geometry=f"SRID=4326;{geometry_wgs84.wkt}",
        source_type=source_type,
        source_flight_id=source_flight_id,
        source_reference=source_reference,
        area_m2=projected.area,
        calculation_method=CALCULATION_METHOD,
        calculation_version=CALCULATION_VERSION,
        calculation_crs=f"EPSG:{calc_epsg}",
        created_by_user_id=created_by_user_id,
    )
    session.add(boundary)
    await session.flush()
    return boundary


async def get_current_boundary(
    session: AsyncSession, *, property_id: uuid.UUID
) -> PropertyBoundary | None:
    return (
        await session.execute(
            select(PropertyBoundary).where(
                PropertyBoundary.property_id == property_id,
                PropertyBoundary.superseded_at.is_(None),
            )
        )
    ).scalar_one_or_none()


async def list_boundary_history(
    session: AsyncSession, *, property_id: uuid.UUID
) -> list[PropertyBoundary]:
    result = await session.execute(
        select(PropertyBoundary)
        .where(PropertyBoundary.property_id == property_id)
        .order_by(PropertyBoundary.version.desc())
    )
    return list(result.scalars().all())


async def get_current_boundaries_for_properties(
    session: AsyncSession, *, property_ids: list[uuid.UUID]
) -> dict[uuid.UUID, PropertyBoundary]:
    """Batched lookup for list views (avoids an N+1 per property - the same
    reasoning as GET /jobs/{id}/flights, app/api/v1/jobs.py)."""
    if not property_ids:
        return {}
    result = await session.execute(
        select(PropertyBoundary).where(
            PropertyBoundary.property_id.in_(property_ids),
            PropertyBoundary.superseded_at.is_(None),
        )
    )
    return {b.property_id: b for b in result.scalars().all()}
