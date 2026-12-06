"""app.jobs.aircraft: per-aircraft grouping and overlapping flights of
different aircraft (docs/adr/0018-multi-aircraft-jobs.md)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.flights.normalization.models import FlightType
from app.jobs.aircraft import (
    AircraftFlightInput,
    AircraftSignal,
    TimeBasis,
    aircraft_key,
    aircraft_nickname,
    flight_window,
    summarize_job_aircraft,
)

T0 = datetime(2026, 5, 12, 8, 0, tzinfo=UTC)


def _flight(
    identifier: str | None = "SN-A",
    *,
    manufacturer: str | None = "DJI",
    nickname: str | None = None,
    pilot: str | None = "Pilot 1",
    start: datetime | None = T0,
    end: datetime | None = None,
    duration: float | None = 600.0,
    volume: float | None = 40.0,
    area: float | None = 20_000.0,
    flight_type: FlightType = FlightType.APPLICATION,
    filename_timestamp: str | None = None,
    local_start: str | None = None,
) -> AircraftFlightInput:
    return AircraftFlightInput(
        flight_id=uuid.uuid4(),
        flight_type=flight_type,
        manufacturer=manufacturer,
        model="Agras T50",
        identifier=identifier,
        nickname=nickname,
        pilot_name=pilot,
        started_at=start,
        ended_at=end,
        duration_seconds=duration,
        application_volume_liters=volume,
        covered_area_m2=area,
        filename_timestamp=filename_timestamp,
        reported_local_start=local_start,
    )


def test_groups_flights_per_aircraft_and_sums_figures():
    a1 = _flight("SN-A", nickname="T50-01")
    a2 = _flight("SN-A", nickname="T50-01", start=T0 + timedelta(minutes=20))
    b1 = _flight("SN-B", nickname="T50-02", pilot="Pilot 2")
    summary = summarize_job_aircraft([a1, a2, b1])

    assert [g.nicknames for g in summary.aircraft] == [["T50-01"], ["T50-02"]]
    first = summary.aircraft[0]
    assert first.key == "dji:SN-A"
    assert first.flight_ids == [a1.flight_id, a2.flight_id]
    assert first.application_flight_count == 2
    assert first.application_volume_liters == pytest.approx(80.0)
    assert first.covered_area_m2 == pytest.approx(40_000.0)
    assert first.duration_seconds == pytest.approx(1200.0)
    assert first.pilot_names == ["Pilot 1"]
    assert summary.unidentified_flight_ids == []


def test_missing_values_are_counted_not_summed_as_zero():
    summary = summarize_job_aircraft(
        [_flight(volume=None, area=None, duration=None), _flight(volume=None, area=None, duration=None)]
    )
    group = summary.aircraft[0]
    assert group.application_volume_liters is None
    assert group.volume_unknown_flight_count == 2
    assert group.covered_area_m2 is None
    assert group.area_unknown_flight_count == 2
    assert group.duration_seconds is None
    assert group.duration_unknown_flight_count == 2


def test_partial_values_sum_the_known_and_count_the_rest():
    summary = summarize_job_aircraft([_flight(volume=35.5), _flight(volume=None)])
    group = summary.aircraft[0]
    assert group.application_volume_liters == pytest.approx(35.5)
    assert group.volume_unknown_flight_count == 1


def test_reconnaissance_flights_do_not_count_as_missing_application_data():
    summary = summarize_job_aircraft(
        [_flight(flight_type=FlightType.RECONNAISSANCE, volume=None, area=None)]
    )
    group = summary.aircraft[0]
    assert group.reconnaissance_flight_count == 1
    assert group.volume_unknown_flight_count == 0
    assert group.area_unknown_flight_count == 0


def test_flight_without_identifier_is_not_grouped_on_nickname():
    unknown_1 = _flight(None, nickname="Drone")
    unknown_2 = _flight(None, nickname="Drone")
    summary = summarize_job_aircraft([unknown_1, unknown_2])
    assert summary.aircraft == []
    assert summary.unidentified_flight_ids == [unknown_1.flight_id, unknown_2.flight_id]
    assert summary.signals == [AircraftSignal.UNIDENTIFIED_AIRCRAFT]


def test_same_serial_from_another_manufacturer_is_another_aircraft():
    assert aircraft_key("DJI", "123") != aircraft_key("XAG", "123")
    assert aircraft_key("DJI", " 123 ") == aircraft_key("dji", "123")
    assert aircraft_key("DJI", "  ") is None


def test_same_pilot_on_overlapping_flights_of_two_aircraft_is_signalled():
    a = _flight("SN-A", start=T0, duration=600)
    b = _flight("SN-B", start=T0 + timedelta(minutes=4), duration=600)
    summary = summarize_job_aircraft([a, b])

    assert len(summary.concurrent_pairs) == 1
    pair = summary.concurrent_pairs[0]
    assert pair.time_basis == TimeBasis.RECORDED
    assert pair.overlap_seconds == pytest.approx(360)
    assert pair.shared_pilot_name == "Pilot 1"
    assert summary.signals == [AircraftSignal.SAME_PILOT_CONCURRENT_AIRCRAFT]


def test_two_pilots_flying_at_once_is_concurrent_without_a_signal():
    a = _flight("SN-A", pilot="Pilot 1")
    b = _flight("SN-B", pilot="Pilot 2", start=T0 + timedelta(minutes=1))
    summary = summarize_job_aircraft([a, b])
    assert len(summary.concurrent_pairs) == 1
    assert summary.concurrent_pairs[0].shared_pilot_name is None
    assert summary.signals == []


def test_unknown_pilot_is_never_treated_as_the_same_pilot():
    summary = summarize_job_aircraft([_flight("SN-A", pilot=None), _flight("SN-B", pilot=None)])
    assert summary.concurrent_pairs[0].shared_pilot_name is None
    assert summary.signals == []


def test_back_to_back_flights_do_not_overlap():
    a = _flight("SN-A", start=T0, duration=600)
    b = _flight("SN-B", start=T0 + timedelta(seconds=600), duration=600)
    assert summarize_job_aircraft([a, b]).concurrent_pairs == []


def test_flights_of_one_aircraft_are_never_a_concurrent_pair():
    summary = summarize_job_aircraft([_flight("SN-A"), _flight("SN-A")])
    assert summary.concurrent_pairs == []
    assert summary.incomparable_pair_count == 0


def test_file_name_times_are_compared_with_each_other():
    a = _flight("SN-A", start=None, filename_timestamp="2025-10-01T04:59:47", duration=475.9)
    b = _flight("SN-B", start=None, filename_timestamp="2025-10-01T05:02:00", duration=461.9)
    pair = summarize_job_aircraft([a, b]).concurrent_pairs[0]
    assert pair.time_basis == TimeBasis.FILE_NAME
    assert pair.overlap_seconds == pytest.approx(475.9 - 133)


def test_different_time_bases_are_not_compared():
    a = _flight("SN-A", start=T0)
    b = _flight("SN-B", start=None, filename_timestamp="2026-05-12T08:00:00")
    summary = summarize_job_aircraft([a, b])
    assert summary.concurrent_pairs == []
    assert summary.incomparable_pair_count == 1
    assert summary.signals == [AircraftSignal.CONCURRENCY_PARTLY_UNKNOWN]


def test_window_needs_an_end_or_a_duration():
    assert flight_window(_flight(start=T0, duration=None)) is None
    no_duration = _flight(start=None, filename_timestamp="2025-10-01T04:59:47", duration=None)
    assert flight_window(no_duration) is None
    assert flight_window(_flight(start=None, duration=600)) is None
    basis, start, end = flight_window(_flight(start=T0, end=T0 + timedelta(minutes=5), duration=None))
    assert (basis, end - start) == (TimeBasis.RECORDED, timedelta(minutes=5))
    basis, _, _ = flight_window(_flight(start=None, local_start="2025-09-02T15:10:56"))
    assert basis == TimeBasis.LOCAL_CLOCK


def test_nickname_is_read_from_any_vendor_section_primary_first():
    assert aircraft_nickname({"dji": {"Aircraft Name": "T50-01"}}) == "T50-01"
    both = {"dji_xlsx": {"Aircraft name": "xlsx"}, "dji": {"Aircraft Name": "kml"}}
    assert aircraft_nickname(both) == "kml"
    assert aircraft_nickname({"xag": {"aircraft name": " N628RZ-1 "}}) == "N628RZ-1"
    assert aircraft_nickname({"dji": {"Aircraft Name": ""}}) is None
    assert aircraft_nickname(None) is None
