import uuid
from datetime import UTC, datetime

from app.flights.normalization.matching import FlightTimeWindow, match_enrichment_row
from app.flights.parsers.base import EnrichmentRow


def _row(started_at: datetime | None, ended_at: datetime | None, row_index: int = 0) -> EnrichmentRow:
    return EnrichmentRow(
        row_index=row_index,
        started_at=started_at,
        ended_at=ended_at,
        duration_seconds=None,
        task_type="Spraying",
        pilot_name="J. de Vries",
        aircraft_nickname="T50-01",
        battery_serial_number="BSN123",
        raw_row_data={},
    )


def test_exactly_one_time_window_candidate_is_matched() -> None:
    flight_id = uuid.uuid4()
    row = _row(datetime(2026, 5, 14, 9, 12, 33, tzinfo=UTC), datetime(2026, 5, 14, 9, 19, 54, tzinfo=UTC))
    candidates = [
        FlightTimeWindow(
            flight_id=flight_id,
            started_at=datetime(2026, 5, 14, 9, 12, 30, tzinfo=UTC),
            ended_at=datetime(2026, 5, 14, 9, 20, 0, tzinfo=UTC),
        )
    ]
    outcome = match_enrichment_row(row, candidates)
    assert outcome.status == "matched"
    assert outcome.flight_id == flight_id
    assert outcome.method == "time_window"


def test_zero_candidates_is_unmatched_not_guessed() -> None:
    row = _row(datetime(2026, 5, 14, 9, 12, 33, tzinfo=UTC), datetime(2026, 5, 14, 9, 19, 54, tzinfo=UTC))
    candidates = [
        FlightTimeWindow(
            flight_id=uuid.uuid4(),
            started_at=datetime(2026, 5, 14, 11, 0, 0, tzinfo=UTC),
            ended_at=datetime(2026, 5, 14, 11, 10, 0, tzinfo=UTC),
        )
    ]
    outcome = match_enrichment_row(row, candidates)
    assert outcome.status == "unmatched"
    assert outcome.flight_id is None
    assert outcome.candidate_flight_ids == []


def test_multiple_time_window_candidates_is_ambiguous_and_merges_nothing() -> None:
    row = _row(datetime(2026, 5, 14, 9, 12, 33, tzinfo=UTC), datetime(2026, 5, 14, 9, 19, 54, tzinfo=UTC))
    flight_a, flight_b = uuid.uuid4(), uuid.uuid4()
    candidates = [
        FlightTimeWindow(
            flight_id=flight_a,
            started_at=datetime(2026, 5, 14, 9, 12, 0, tzinfo=UTC),
            ended_at=datetime(2026, 5, 14, 9, 20, 0, tzinfo=UTC),
        ),
        FlightTimeWindow(
            flight_id=flight_b,
            started_at=datetime(2026, 5, 14, 9, 12, 10, tzinfo=UTC),
            ended_at=datetime(2026, 5, 14, 9, 20, 10, tzinfo=UTC),
        ),
    ]
    outcome = match_enrichment_row(row, candidates)
    assert outcome.status == "ambiguous"
    assert outcome.flight_id is None
    assert set(outcome.candidate_flight_ids) == {flight_a, flight_b}


def test_already_claimed_flight_is_excluded_from_candidates() -> None:
    # Two rows in the same file must never both claim the same flight.
    row = _row(datetime(2026, 5, 14, 9, 12, 33, tzinfo=UTC), datetime(2026, 5, 14, 9, 19, 54, tzinfo=UTC))
    flight_id = uuid.uuid4()
    candidates = [
        FlightTimeWindow(
            flight_id=flight_id,
            started_at=datetime(2026, 5, 14, 9, 12, 0, tzinfo=UTC),
            ended_at=datetime(2026, 5, 14, 9, 20, 0, tzinfo=UTC),
        )
    ]
    outcome = match_enrichment_row(row, candidates, already_claimed={flight_id})
    assert outcome.status == "unmatched"


def test_candidate_missing_timestamps_is_never_a_match() -> None:
    row = _row(datetime(2026, 5, 14, 9, 12, 33, tzinfo=UTC), datetime(2026, 5, 14, 9, 19, 54, tzinfo=UTC))
    candidates = [FlightTimeWindow(flight_id=uuid.uuid4(), started_at=None, ended_at=None)]
    outcome = match_enrichment_row(row, candidates)
    assert outcome.status == "unmatched"


def test_row_with_no_started_at_is_never_a_match() -> None:
    row = _row(None, None)
    candidates = [
        FlightTimeWindow(
            flight_id=uuid.uuid4(),
            started_at=datetime(2026, 5, 14, 9, 12, 0, tzinfo=UTC),
            ended_at=datetime(2026, 5, 14, 9, 20, 0, tzinfo=UTC),
        )
    ]
    outcome = match_enrichment_row(row, candidates)
    assert outcome.status == "unmatched"
