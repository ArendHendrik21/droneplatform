"""Database-level guarantees for application records (migration 0010;
docs/adr/0005-application-record.md): tenant RLS on the new table, the
"exactly one parent" rule on the shared provenance table, and the rule that
a voided record always carries its reason."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application_records.models import ApplicationRecord, TypeOfUse
from app.flights.normalization.models import DerivationType, FlightValueProvenance
from app.jobs.models import Job
from tests.integration.conftest import requires_database, scoped

pytestmark = requires_database


async def _record_for(session: AsyncSession, organization_id) -> ApplicationRecord:
    job = Job(organization_id=organization_id, reference="RLS job")
    session.add(job)
    await session.flush()
    record = ApplicationRecord(
        organization_id=organization_id, job_id=job.id, type_of_use=TypeOfUse.SURFACE_AREA
    )
    session.add(record)
    await session.flush()
    return record


async def test_another_organization_cannot_read_an_application_record(
    db_session: AsyncSession, two_organizations
) -> None:
    org_a, org_b = two_organizations["org_a_id"], two_organizations["org_b_id"]
    await scoped(db_session, organization_id=org_a, user_id=two_organizations["user_a_id"])
    record = await _record_for(db_session, org_a)
    known_id = record.id

    await scoped(db_session, organization_id=org_b, user_id=two_organizations["user_b_id"])
    assert await db_session.get(ApplicationRecord, known_id, populate_existing=True) is None
    assert (await db_session.execute(select(ApplicationRecord))).scalars().all() == []


async def test_provenance_row_needs_exactly_one_parent(db_session: AsyncSession, two_organizations) -> None:
    org_a = two_organizations["org_a_id"]
    await scoped(db_session, organization_id=org_a, user_id=two_organizations["user_a_id"])
    await _record_for(db_session, org_a)

    async with db_session.begin_nested():
        db_session.add(
            FlightValueProvenance(
                organization_id=org_a, field_name="product_name", derivation_type=DerivationType.USER_ENTERED
            )
        )
        with pytest.raises(DBAPIError, match="ck_flight_value_provenance_one_parent"):
            await db_session.flush()


async def test_voided_record_must_carry_a_reason(db_session: AsyncSession, two_organizations) -> None:
    org_a = two_organizations["org_a_id"]
    await scoped(db_session, organization_id=org_a, user_id=two_organizations["user_a_id"])
    record = await _record_for(db_session, org_a)

    async with db_session.begin_nested():
        record.voided_at = datetime.now(UTC)
        with pytest.raises(DBAPIError, match="ck_application_void_reason"):
            await db_session.flush()
