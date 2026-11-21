"""Operator choice of a Flight's flight_type (FLIGHT_DATA_SPEC.md §7: "from
the source where a source distinguishes survey/mapping tasks from
spray/spread tasks, otherwise from operator input").

No DJI or XAG export seen so far says whether a flight sprayed
(app.flights.normalization.service.determine_flight_type), so the operator
says it. The choice is a USER_ENTERED provenance row for field
"flight_type" with no source file. Reprocessing deletes only the
provenance of the file being reprocessed, so the row survives, and every
reprocess honours the newest operator choice over the parser's default.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.flights.normalization.models import DerivationType, FlightType, FlightValueProvenance

FIELD_NAME = "flight_type"
SOURCE_FORMAT = "operator"


async def operator_flight_type(session: AsyncSession, flight_id: uuid.UUID) -> FlightType | None:
    row = (
        await session.execute(
            select(FlightValueProvenance.normalized_value)
            .where(
                FlightValueProvenance.flight_id == flight_id,
                FlightValueProvenance.field_name == FIELD_NAME,
                FlightValueProvenance.derivation_type == DerivationType.USER_ENTERED,
            )
            .order_by(FlightValueProvenance.created_at.desc(), FlightValueProvenance.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return FlightType(row) if row else None


def operator_choice_row(
    *, organization_id: uuid.UUID, flight_id: uuid.UUID, flight_type: FlightType, previous: FlightType
) -> FlightValueProvenance:
    return FlightValueProvenance(
        organization_id=organization_id,
        flight_id=flight_id,
        field_name=FIELD_NAME,
        source_file_id=None,
        source_format=SOURCE_FORMAT,
        source_field=None,
        source_value=previous.value,
        normalized_value=flight_type.value,
        derivation_type=DerivationType.USER_ENTERED,
    )
