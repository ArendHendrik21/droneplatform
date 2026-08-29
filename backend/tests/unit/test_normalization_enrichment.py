import uuid
from datetime import UTC, datetime

from app.flights.normalization.models import DerivationType
from app.flights.normalization.service import CurrentFlightState, merge_enrichment_row
from app.flights.parsers.base import EnrichmentRow


def _row(**overrides) -> EnrichmentRow:
    defaults = dict(
        row_index=0,
        started_at=datetime(2026, 5, 14, 9, 12, 33, tzinfo=UTC),
        ended_at=datetime(2026, 5, 14, 9, 19, 54, tzinfo=UTC),
        duration_seconds=441.0,
        task_type="Spraying",
        pilot_name="J. de Vries",
        aircraft_nickname="T50-01",
        battery_serial_number="BSN4A17K2200193",
        raw_row_data={"Pliot Name": "J. de Vries"},
        warnings=[],
    )
    defaults.update(overrides)
    return EnrichmentRow(**defaults)


def _current(**overrides) -> CurrentFlightState:
    defaults = dict(
        pilot_name=None, task_type=None, started_at=None, ended_at=None,
        duration_seconds=None, source_specific_data=None,
    )
    defaults.update(overrides)
    return CurrentFlightState(**defaults)


def test_fills_pilot_name_gap_with_source_provenance() -> None:
    result = merge_enrichment_row(
        _row(), _current(), source_file_id=uuid.uuid4(), source_format="dji_xlsx",
        manufacturer_key="dji_xlsx",
    )
    assert result.field_updates["pilot_name"] == "J. de Vries"
    prov = next(p for p in result.provenance_records if p.field_name == "pilot_name")
    assert prov.derivation_type == DerivationType.SOURCE
    assert prov.source_field == "Pliot Name"


def test_never_overwrites_a_pilot_name_the_primary_source_already_set() -> None:
    result = merge_enrichment_row(
        _row(), _current(pilot_name="Someone Else"), source_file_id=uuid.uuid4(),
        source_format="dji_xlsx", manufacturer_key="dji_xlsx",
    )
    assert "pilot_name" not in result.field_updates


def test_fills_timing_gap_only_when_primary_lacked_it() -> None:
    result = merge_enrichment_row(
        _row(), _current(started_at=datetime(2020, 1, 1, tzinfo=UTC)), source_file_id=uuid.uuid4(),
        source_format="dji_xlsx", manufacturer_key="dji_xlsx",
    )
    assert "started_at" not in result.field_updates
    assert "ended_at" in result.field_updates  # current.ended_at was None


def test_battery_and_nickname_always_written_into_namespaced_source_specific_data() -> None:
    result = merge_enrichment_row(
        _row(), _current(source_specific_data={"dji": {"DroneModel": "DJI Agras T40"}}),
        source_file_id=uuid.uuid4(), source_format="dji_xlsx", manufacturer_key="dji_xlsx",
    )
    updated = result.field_updates["source_specific_data"]
    assert updated["dji"] == {"DroneModel": "DJI Agras T40"}  # primary namespace untouched
    assert updated["dji_xlsx"]["Battery SN"] == "BSN4A17K2200193"
    assert updated["dji_xlsx"]["Aircraft name"] == "T50-01"


def test_duration_mismatch_beyond_tolerance_is_a_warning_not_a_field_overwrite() -> None:
    result = merge_enrichment_row(
        _row(duration_seconds=999.0), _current(duration_seconds=441.0),
        source_file_id=uuid.uuid4(), source_format="dji_xlsx", manufacturer_key="dji_xlsx",
    )
    assert any("duration_mismatch_between_kml_and_excel" in w for w in result.quality_warnings)
    assert "duration_seconds" not in result.field_updates


def test_duration_within_tolerance_is_not_flagged() -> None:
    result = merge_enrichment_row(
        _row(duration_seconds=443.0), _current(duration_seconds=441.0),
        source_file_id=uuid.uuid4(), source_format="dji_xlsx", manufacturer_key="dji_xlsx",
    )
    assert not any("duration_mismatch" in w for w in result.quality_warnings)


def test_reprocessing_identical_content_produces_no_source_specific_data_update() -> None:
    # Idempotency: a second merge of the exact same row against a Flight that
    # already has this data must not report a field_update, since nothing
    # actually changed - this is what the caller uses to decide whether to
    # bump result_dataset_version (app/processing/tasks.py).
    row = _row()
    already_merged = _current(
        source_specific_data={"dji_xlsx": {"Battery SN": "BSN4A17K2200193", "Aircraft name": "T50-01"}}
    )
    result = merge_enrichment_row(
        row, already_merged, source_file_id=uuid.uuid4(), source_format="dji_xlsx",
        manufacturer_key="dji_xlsx",
    )
    assert "source_specific_data" not in result.field_updates


def test_reprocessing_with_a_new_battery_value_does_update() -> None:
    row = _row(battery_serial_number="BSN-NEW-VALUE")
    already_merged = _current(
        source_specific_data={"dji_xlsx": {"Battery SN": "BSN4A17K2200193", "Aircraft name": "T50-01"}}
    )
    result = merge_enrichment_row(
        row, already_merged, source_file_id=uuid.uuid4(), source_format="dji_xlsx",
        manufacturer_key="dji_xlsx",
    )
    assert result.field_updates["source_specific_data"]["dji_xlsx"]["Battery SN"] == "BSN-NEW-VALUE"


def test_row_warnings_are_namespaced_by_row_index() -> None:
    result = merge_enrichment_row(
        _row(row_index=3, warnings=["unparseable_flight_duration"]), _current(),
        source_file_id=uuid.uuid4(), source_format="dji_xlsx", manufacturer_key="dji_xlsx",
    )
    assert "excel_row_3:unparseable_flight_duration" in result.quality_warnings
