"""Deterministic enrichment-row-to-Flight matching (ADR 0002 decision 2).

Time-window containment is the only automatic signal - aircraft nickname was
considered and rejected as a refinement (no KML-side field is proven to carry
the same value; see the ADR). Pure functions, independent of the ORM/DB, so
matching logic is unit-testable without any fixture beyond plain data.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from app.flights.parsers.base import EnrichmentRow

DEFAULT_TIME_TOLERANCE = timedelta(seconds=60)

MatchStatus = Literal["matched", "ambiguous", "unmatched"]


@dataclass(frozen=True, slots=True)
class FlightTimeWindow:
    """The minimal shape matching needs from a candidate Flight - avoids
    coupling this module to the ORM model.
    """

    flight_id: uuid.UUID
    started_at: datetime | None
    ended_at: datetime | None


@dataclass(frozen=True, slots=True)
class MatchOutcome:
    status: MatchStatus
    flight_id: uuid.UUID | None
    candidate_flight_ids: list[uuid.UUID]
    method: str | None


def _overlaps_or_within_tolerance(
    row: EnrichmentRow, candidate: FlightTimeWindow, tolerance: timedelta
) -> bool:
    if candidate.started_at is None or candidate.ended_at is None:
        return False
    if row.started_at is None:
        return False
    row_end = row.ended_at or row.started_at
    window_start = candidate.started_at - tolerance
    window_end = candidate.ended_at + tolerance
    # Interval overlap test: [row.started_at, row_end] intersects
    # [window_start, window_end].
    return row.started_at <= window_end and row_end >= window_start


def match_enrichment_row(
    row: EnrichmentRow,
    candidates: list[FlightTimeWindow],
    *,
    already_claimed: set[uuid.UUID] = frozenset(),
    tolerance: timedelta = DEFAULT_TIME_TOLERANCE,
) -> MatchOutcome:
    """Match one enrichment row against candidate flights in the same Job.
    already_claimed excludes flights another row in the same processing pass
    already matched, so one file cannot double-assign two rows to one flight.
    """
    eligible = [c for c in candidates if c.flight_id not in already_claimed]
    time_matches = [c for c in eligible if _overlaps_or_within_tolerance(row, c, tolerance)]

    if len(time_matches) == 1:
        return MatchOutcome(
            status="matched",
            flight_id=time_matches[0].flight_id,
            candidate_flight_ids=[time_matches[0].flight_id],
            method="time_window",
        )
    if len(time_matches) == 0:
        return MatchOutcome(status="unmatched", flight_id=None, candidate_flight_ids=[], method=None)

    return MatchOutcome(
        status="ambiguous",
        flight_id=None,
        candidate_flight_ids=[c.flight_id for c in time_matches],
        method=None,
    )
