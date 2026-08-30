"""Proves the database-level guarantee behind boundary versioning
(docs/adr/0004-property-boundary.md §3): at most one "current"
(superseded_at IS NULL) PropertyBoundary per Property, enforced by a partial
unique index - not merely by application code discipline.
"""

import pytest
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.properties.models import Property, PropertyBoundary, PropertyBoundarySource
from tests.integration.conftest import requires_database, scoped

pytestmark = requires_database

_SQUARE = "SRID=4326;MULTIPOLYGON(((5.12 52.09,5.13 52.09,5.13 52.10,5.12 52.10,5.12 52.09)))"


async def test_two_concurrent_current_boundaries_for_one_property_are_rejected(
    db_session: AsyncSession, two_organizations
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)

    property_ = Property(organization_id=org_id, name="Test field")
    db_session.add(property_)
    await db_session.flush()

    db_session.add(
        PropertyBoundary(
            organization_id=org_id,
            property_id=property_.id,
            version=1,
            geometry=_SQUARE,
            source_type=PropertyBoundarySource.DRAWN,
            area_m2=10_000,
            calculation_method="geometry_area",
            calculation_version=1,
            calculation_crs="EPSG:32631",
        )
    )
    await db_session.flush()

    # A second row with superseded_at still NULL for the same property -
    # exactly the bug create_boundary_version's supersede-then-insert
    # sequence is designed to prevent - must be rejected at the database
    # level even if application code ever forgot to supersede the first.
    db_session.add(
        PropertyBoundary(
            organization_id=org_id,
            property_id=property_.id,
            version=2,
            geometry=_SQUARE,
            source_type=PropertyBoundarySource.DRAWN,
            area_m2=20_000,
            calculation_method="geometry_area",
            calculation_version=1,
            calculation_crs="EPSG:32631",
        )
    )
    with pytest.raises(DBAPIError):
        await db_session.flush()
    await db_session.rollback()
