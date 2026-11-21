"""Regression tests against real DJI Agras (AGMS) and XAG KML exports
(fixtures/dji-agras/agms-demo, fixtures/xag). Before parser version 2 every
real DJI export was rejected as "unsupported format" and the XAG export
lost its start time, aircraft, duration, volume and dose - the earlier
synthetic fixtures did not look like what the manufacturers actually export
(docs/research/dji-agras-bronformaten.md §5a, §5b)."""

from pathlib import Path

import pytest

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.registry import identify_parser, parse_flight_source

REPO_FIXTURES = Path(__file__).parent.parent.parent.parent / "fixtures"
DJI_DIR = REPO_FIXTURES / "dji-agras" / "agms-demo"
DJI_FILES = sorted(DJI_DIR.glob("*.kml"))
XAG_FILE = REPO_FIXTURES / "xag" / "xag_demo_export.kml"
DJI_SHORT = "Demo Drone_20251001053422_R2907227239.kml"


def _values(parsed) -> dict:
    return {v.field_name: v for v in parsed.extracted_values}


def test_fixture_set_is_present() -> None:
    assert len(DJI_FILES) == 3
    assert XAG_FILE.exists()


@pytest.mark.parametrize("path", DJI_FILES, ids=lambda p: p.name)
def test_every_real_dji_export_is_recognised_and_parsed(path: Path) -> None:
    source_format, parsed = parse_flight_source(path.name, path.read_bytes())
    assert source_format is SourceFormat.DJI_KML
    assert parsed.aircraft_manufacturer == "DJI"
    assert parsed.route_geometry is not None
    assert parsed.aircraft_identifier == "1581F6BU5237T0C1N0AA"
    assert parsed.application_volume_liters is not None


def test_dji_detection_does_not_depend_on_the_file_name() -> None:
    content = (DJI_DIR / DJI_SHORT).read_bytes()
    # A renamed file still has the AGMS field signature.
    parser = identify_parser("upload.kml", content)
    assert parser.source_format is SourceFormat.DJI_KML


def test_dji_fields_units_and_provenance() -> None:
    path = DJI_DIR / DJI_SHORT
    _, parsed = parse_flight_source(path.name, path.read_bytes())
    values = _values(parsed)

    assert parsed.pilot_name == "Danny Fobian"
    assert parsed.swath_width_m == pytest.approx(7.834)

    # "Spray amount" 38441 mL -> 38.441 L, both recorded.
    assert parsed.application_volume_liters == pytest.approx(38.441)
    volume = values["application_volume_liters"]
    assert (volume.source_value, volume.source_unit) == ("38441", "mL")
    assert (volume.normalized_value, volume.normalized_unit) == ("38.441", "L")

    # "Flight Time" 461899 ms -> 461.899 s.
    assert parsed.duration_seconds == pytest.approx(461.899)
    assert values["duration_seconds"].source_unit == "ms"

    # No timestamps in the file; the file-name time is kept, not invented
    # into started_at, because its time zone is not established.
    assert parsed.started_at is None
    assert parsed.task_metadata["filename_timestamp"] == "2025-10-01T05:34:22"
    assert parsed.task_metadata["filename_timestamp_timezone"] == "unverified"
    assert parsed.task_metadata["record_id"] == "R2907227239"
    assert "start_time_from_filename_timezone_unverified" in parsed.warnings

    # Volume present, product name absent: the narrow warning, not
    # "application data unavailable".
    assert "application_product_unavailable" in parsed.warnings
    assert "application_data_unavailable" not in parsed.warnings

    # Fields with an unestablished unit or meaning stay verbatim only.
    raw = parsed.source_specific_data["dji"]
    assert raw["Task Area"] == "5.0920181972"
    assert raw["Aircraft Name"] == "Demo Drone"
    assert parsed.aircraft_model is None


def test_xag_fields_units_and_provenance() -> None:
    source_format, parsed = parse_flight_source(XAG_FILE.name, XAG_FILE.read_bytes())
    values = _values(parsed)

    assert source_format is SourceFormat.XAG_KML
    assert parsed.aircraft_identifier == "186324P18223443D491Y"
    assert parsed.swath_width_m == pytest.approx(6.1)
    assert parsed.field_boundary_geometry is not None
    assert parsed.route_geometry is not None

    assert parsed.duration_seconds == pytest.approx(9912.64)
    assert parsed.application_volume_liters == pytest.approx(1415.6926302070376)

    # "dosage" 4.47 mL/m² -> 44.7 L/ha.
    assert parsed.application_dosage_value == pytest.approx(44.7)
    assert parsed.application_dosage_unit == "L/ha"
    dose = values["application_dosage_value"]
    assert (dose.source_value, dose.source_unit) == ("4.47(ml/㎡)", "mL/m2")
    assert (dose.normalized_value, dose.normalized_unit) == ("44.7", "L/ha")

    # Local start without a time zone: kept, not turned into started_at.
    assert parsed.started_at is None
    assert parsed.task_metadata["reported_local_start"] == "2025-09-02T15:10:56"
    assert "start_time_without_timezone" in parsed.warnings

    # The masked phone number in "user name" is not a pilot name.
    assert parsed.pilot_name is None


def test_unit_conversions_are_explicit() -> None:
    from app.flights.parsers.generic import _ML_PER_M2_TO_L_PER_HA, _format_number

    # 1 mL/m² over 10 000 m² = 10 000 mL = 10 L per hectare.
    assert _ML_PER_M2_TO_L_PER_HA == 10.0
    assert _format_number(38441 / 1000) == "38.441"
    assert _format_number(4.47 * 10) == "44.7"
    assert _format_number(461899 / 1000) == "461.899"
    assert _format_number(1.0) == "1"
