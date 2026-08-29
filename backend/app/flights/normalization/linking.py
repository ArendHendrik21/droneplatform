"""Query helpers over flight_source_links (ADR 0002 decision 1). Kept here
rather than duplicated across API/task code, since Flight no longer carries
its own source_file_id column.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.flights.normalization.models import FlightSourceLink, FlightSourceRole


async def get_primary_link(session: AsyncSession, *, flight_id: uuid.UUID) -> FlightSourceLink | None:
    result = await session.execute(
        select(FlightSourceLink).where(
            FlightSourceLink.flight_id == flight_id, FlightSourceLink.role == FlightSourceRole.PRIMARY
        )
    )
    return result.scalars().first()


async def get_flight_id_for_primary_source_file(
    session: AsyncSession, *, source_file_id: uuid.UUID
) -> uuid.UUID | None:
    result = await session.execute(
        select(FlightSourceLink.flight_id).where(
            FlightSourceLink.source_file_id == source_file_id,
            FlightSourceLink.role == FlightSourceRole.PRIMARY,
        )
    )
    return result.scalars().first()


async def list_links_for_flight(session: AsyncSession, *, flight_id: uuid.UUID) -> list[FlightSourceLink]:
    result = await session.execute(
        select(FlightSourceLink)
        .where(FlightSourceLink.flight_id == flight_id)
        .order_by(FlightSourceLink.role, FlightSourceLink.source_row_index)
    )
    return list(result.scalars().all())


async def list_links_for_source_file(
    session: AsyncSession, *, source_file_id: uuid.UUID
) -> list[FlightSourceLink]:
    result = await session.execute(
        select(FlightSourceLink)
        .where(FlightSourceLink.source_file_id == source_file_id)
        .order_by(FlightSourceLink.source_row_index)
    )
    return list(result.scalars().all())
