"""Which aircraft flew a job, and did they fly at the same time
(docs/adr/0018-multi-aircraft-jobs.md).

Operators fly several drones on one parcel - one pilot per drone, or one
pilot flying several from a single controller (DJI Multi-Aircraft Control).
Each drone exports its own flight logs, so a job ends up with flights from
several aircraft. This module groups them per aircraft and finds flights of
different aircraft that overlap in time.

Pure functions over plain inputs (flight_input adapts a stored Flight): no
database, so every rule is unit-tested on its own. Missing data is not zero (ARCHITECTURE.md §2.3): a sum only
covers flights that carry the value, and the number of flights without it is
reported next to it.
"""

import enum
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.flights.normalization.models import Flight, FlightType

# Source-specific keys that carry the operator's own name for an aircraft
# (DJI KML "Aircraft Name", DJI XLSX "Aircraft name", XAG "aircraft name").
# A nickname is a label, never an identity: two aircraft can share one.
_NICKNAME_KEYS = frozenset({"aircraft name"})


class TimeBasis(enum.StrEnum):
    """Where a flight's time window comes from. Windows are only compared
    on the same basis - a recorded UTC time and a clock time without a zone
    cannot be put on one axis."""

    RECORDED = "recorded"  # started_at (and ended_at or duration) from the source
    FILE_NAME = "file_name"  # DJI AGMS file name timestamp, zone not established
    LOCAL_CLOCK = "local_clock"  # source wall-clock start without a zone (XAG "work time")


class AircraftSignal(enum.StrEnum):
    # Flights of different aircraft overlap in time and name the same pilot.
    SAME_PILOT_CONCURRENT_AIRCRAFT = "same_pilot_concurrent_aircraft"
    # Some flights carry no aircraft identifier, so they belong to no aircraft.
    UNIDENTIFIED_AIRCRAFT = "unidentified_aircraft"
    # Several aircraft, but for some pairs of their flights the time windows
    # cannot be compared (no time, no duration, or different bases).
    CONCURRENCY_PARTLY_UNKNOWN = "concurrency_partly_unknown"


@dataclass(frozen=True, slots=True)
class AircraftFlightInput:
    flight_id: object
    flight_type: FlightType
    manufacturer: str | None
    model: str | None
    identifier: str | None
    nickname: str | None
    pilot_name: str | None
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: float | None
    application_volume_liters: float | None
    covered_area_m2: float | None
    filename_timestamp: str | None = None
    reported_local_start: str | None = None


@dataclass(slots=True)
class AircraftGroup:
    key: str
    manufacturer: str | None
    model: str | None
    identifier: str
    nicknames: list[str] = field(default_factory=list)
    pilot_names: list[str] = field(default_factory=list)
    flight_ids: list[object] = field(default_factory=list)
    application_flight_count: int = 0
    reconnaissance_flight_count: int = 0
    duration_seconds: float | None = None
    duration_unknown_flight_count: int = 0
    application_volume_liters: float | None = None
    volume_unknown_flight_count: int = 0
    covered_area_m2: float | None = None
    area_unknown_flight_count: int = 0


@dataclass(frozen=True, slots=True)
class ConcurrentFlightPair:
    flight_a_id: object
    flight_b_id: object
    aircraft_a_key: str
    aircraft_b_key: str
    time_basis: TimeBasis
    overlap_seconds: float
    shared_pilot_name: str | None


@dataclass(slots=True)
class JobAircraftSummary:
    aircraft: list[AircraftGroup]
    unidentified_flight_ids: list[object]
    concurrent_pairs: list[ConcurrentFlightPair]
    incomparable_pair_count: int
    signals: list[AircraftSignal]


def aircraft_nickname(source_specific_data: dict | None) -> str | None:
    """The operator's name for the aircraft from any vendor section, primary
    source first (sections sorted: "dji" before "dji_xlsx")."""
    for section_name in sorted(source_specific_data or {}):
        section = (source_specific_data or {})[section_name]
        if not isinstance(section, dict):
            continue
        for key, value in section.items():
            if key.strip().lower() in _NICKNAME_KEYS and isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _float_or_none(value: object) -> float | None:
    return None if value is None else float(value)  # Numeric columns are Decimal


def flight_input(flight: Flight) -> AircraftFlightInput:
    """A stored flight as input to summarize_job_aircraft. The job page
    (GET /jobs/{id}/aircraft) and the customer report both go through here,
    so the report can never group or sum differently (PROJECT_SPEC §15)."""
    metadata = flight.task_metadata or {}
    return AircraftFlightInput(
        flight_id=flight.id,
        flight_type=flight.flight_type,
        manufacturer=flight.aircraft_manufacturer,
        model=flight.aircraft_model,
        identifier=flight.aircraft_identifier,
        nickname=aircraft_nickname(flight.source_specific_data),
        pilot_name=flight.pilot_name,
        started_at=flight.started_at,
        ended_at=flight.ended_at,
        duration_seconds=_float_or_none(flight.duration_seconds),
        application_volume_liters=_float_or_none(flight.application_volume_liters),
        covered_area_m2=_float_or_none(flight.covered_area_m2),
        filename_timestamp=metadata.get("filename_timestamp"),
        reported_local_start=metadata.get("reported_local_start"),
    )


def aircraft_key(manufacturer: str | None, identifier: str | None) -> str | None:
    """One aircraft = one manufacturer + hardware identifier. No identifier,
    no aircraft: grouping on a nickname or model would merge drones that
    only share a label (ADR 0002 rejected nickname as an identity)."""
    if identifier is None or not identifier.strip():
        return None
    return f"{(manufacturer or 'unknown').strip().lower()}:{identifier.strip()}"


def _add(total: float | None, value: float) -> float:
    return value if total is None else total + value


def _parse_naive(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.replace(tzinfo=None)


def flight_window(flight: AircraftFlightInput) -> tuple[TimeBasis, datetime, datetime] | None:
    """The flight's time window and what it rests on, or None when the
    source gives no start or no end/duration. Never guesses a duration."""
    duration = (
        timedelta(seconds=flight.duration_seconds)
        if flight.duration_seconds is not None and flight.duration_seconds > 0
        else None
    )
    if flight.started_at is not None:
        end = flight.ended_at or (flight.started_at + duration if duration else None)
        if end is None or end <= flight.started_at:
            return None
        return TimeBasis.RECORDED, flight.started_at, end
    for basis, raw in (
        (TimeBasis.FILE_NAME, flight.filename_timestamp),
        (TimeBasis.LOCAL_CLOCK, flight.reported_local_start),
    ):
        start = _parse_naive(raw)
        if start is not None:
            return (basis, start, start + duration) if duration else None
    return None


def summarize_job_aircraft(flights: list[AircraftFlightInput]) -> JobAircraftSummary:
    groups: dict[str, AircraftGroup] = {}
    flight_keys: dict[int, str] = {}
    unidentified: list[object] = []

    for index, flight in enumerate(flights):
        key = aircraft_key(flight.manufacturer, flight.identifier)
        if key is None:
            unidentified.append(flight.flight_id)
            continue
        flight_keys[index] = key
        group = groups.get(key)
        if group is None:
            group = groups[key] = AircraftGroup(
                key=key,
                manufacturer=flight.manufacturer,
                model=flight.model,
                identifier=(flight.identifier or "").strip(),
            )
        if group.model is None and flight.model:
            group.model = flight.model
        if flight.nickname and flight.nickname not in group.nicknames:
            group.nicknames.append(flight.nickname)
        if flight.pilot_name and flight.pilot_name not in group.pilot_names:
            group.pilot_names.append(flight.pilot_name)
        group.flight_ids.append(flight.flight_id)

        if flight.duration_seconds is None:
            group.duration_unknown_flight_count += 1
        else:
            group.duration_seconds = _add(group.duration_seconds, flight.duration_seconds)

        if flight.flight_type == FlightType.APPLICATION:
            group.application_flight_count += 1
            if flight.application_volume_liters is None:
                group.volume_unknown_flight_count += 1
            else:
                group.application_volume_liters = _add(
                    group.application_volume_liters, flight.application_volume_liters
                )
            if flight.covered_area_m2 is None:
                group.area_unknown_flight_count += 1
            else:
                group.covered_area_m2 = _add(group.covered_area_m2, flight.covered_area_m2)
        else:
            group.reconnaissance_flight_count += 1

    windows = {i: flight_window(flights[i]) for i in flight_keys}
    pairs: list[ConcurrentFlightPair] = []
    incomparable = 0
    indices = sorted(flight_keys)
    for pos, i in enumerate(indices):
        for j in indices[pos + 1 :]:
            if flight_keys[i] == flight_keys[j]:
                continue  # one aircraft cannot fly two flights at once
            a, b = windows[i], windows[j]
            if a is None or b is None or a[0] != b[0]:
                incomparable += 1
                continue
            overlap = min(a[2], b[2]) - max(a[1], b[1])
            if overlap.total_seconds() <= 0:
                continue
            pilot_a, pilot_b = flights[i].pilot_name, flights[j].pilot_name
            shared = pilot_a if pilot_a and pilot_b and pilot_a.strip() == pilot_b.strip() else None
            pairs.append(
                ConcurrentFlightPair(
                    flight_a_id=flights[i].flight_id,
                    flight_b_id=flights[j].flight_id,
                    aircraft_a_key=flight_keys[i],
                    aircraft_b_key=flight_keys[j],
                    time_basis=a[0],
                    overlap_seconds=overlap.total_seconds(),
                    shared_pilot_name=shared,
                )
            )

    signals: list[AircraftSignal] = []
    if any(p.shared_pilot_name for p in pairs):
        signals.append(AircraftSignal.SAME_PILOT_CONCURRENT_AIRCRAFT)
    if unidentified:
        signals.append(AircraftSignal.UNIDENTIFIED_AIRCRAFT)
    if incomparable:
        signals.append(AircraftSignal.CONCURRENCY_PARTLY_UNKNOWN)

    ordered = sorted(groups.values(), key=lambda g: ((g.nicknames or [g.identifier])[0].lower(), g.key))
    return JobAircraftSummary(
        aircraft=ordered,
        unidentified_flight_ids=unidentified,
        concurrent_pairs=pairs,
        incomparable_pair_count=incomparable,
        signals=signals,
    )
