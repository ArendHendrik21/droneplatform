from datetime import UTC, datetime

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.dji.excel_parser import DJIExcelParser


def test_detect_by_filename() -> None:
    parser = DJIExcelParser()
    assert parser.detect("DJI_Agras_flight_record.xlsx", b"") is True


def test_detect_by_sheet_name(dji_sample_xlsx_bytes: bytes) -> None:
    parser = DJIExcelParser()
    assert parser.detect("team_task_report.xlsx", dji_sample_xlsx_bytes) is True


def test_detect_rejects_non_xlsx_extension() -> None:
    parser = DJIExcelParser()
    assert parser.detect("mission.kml", b"") is False


def test_parse_enrichment_yields_one_row_per_data_row(dji_sample_xlsx_bytes: bytes) -> None:
    parser = DJIExcelParser()
    result = parser.parse_enrichment(dji_sample_xlsx_bytes)

    assert result.source_format == SourceFormat.DJI_XLSX
    assert result.manufacturer == "DJI"
    # The fixture's `flight record` sheet has 5 data rows below the header
    # (fixtures/dji-agras/agms_flight_record.xlsx: dimension A1:F6).
    assert len(result.rows) == 5
    assert [r.row_index for r in result.rows] == [0, 1, 2, 3, 4]


def test_parse_enrichment_extracts_known_columns_including_the_dji_typo(dji_sample_xlsx_bytes: bytes) -> None:
    parser = DJIExcelParser()
    result = parser.parse_enrichment(dji_sample_xlsx_bytes)

    first = result.rows[0]
    assert first.pilot_name == "J. de Vries"  # from the "Pliot Name" column - typo not corrected
    assert first.aircraft_nickname == "T50-01"
    assert first.battery_serial_number == "BSN4A17K2200193"
    assert first.task_type == "Spraying"
    assert first.duration_seconds == 441.0  # "07:21" -> 7*60+21
    assert first.started_at == datetime(2026, 5, 14, 9, 12, 33, tzinfo=UTC)
    assert first.ended_at == datetime(2026, 5, 14, 9, 19, 54, tzinfo=UTC)
    assert first.raw_row_data["Battery SN"] == "BSN4A17K2200193"


def test_parse_enrichment_task_type_varies_across_rows(dji_sample_xlsx_bytes: bytes) -> None:
    parser = DJIExcelParser()
    result = parser.parse_enrichment(dji_sample_xlsx_bytes)
    task_types = {r.task_type for r in result.rows}
    assert task_types == {"Spraying", "Spreading"}


def test_parse_enrichment_is_tolerant_of_unknown_and_missing_columns() -> None:
    import io

    import openpyxl

    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    sheet.append(["Flight time", "Task Type", "Some Future Column"])
    sheet.append(["2026-06-01 08:00:00-08:05:00", "Spraying", "unexpected value"])
    buf = io.BytesIO()
    wb.save(buf)

    parser = DJIExcelParser()
    result = parser.parse_enrichment(buf.getvalue())

    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.task_type == "Spraying"
    assert row.pilot_name is None  # column absent - never invented
    assert row.battery_serial_number is None


def test_parse_enrichment_raises_for_header_only_sheet() -> None:
    # Mirrors the KML parser's "contains no Placemark elements" precedent -
    # a source with structurally nothing to process is a parse failure, not
    # a silent no-op success.
    import io

    import openpyxl
    import pytest

    from app.flights.parsers.base import ParserError

    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    sheet.append(["Flight time", "Task Type"])
    buf = io.BytesIO()
    wb.save(buf)

    parser = DJIExcelParser()
    with pytest.raises(ParserError, match="no data rows"):
        parser.parse_enrichment(buf.getvalue())


def test_parse_enrichment_crossing_midnight_leaves_ended_at_unset_with_warning() -> None:
    import io

    import openpyxl

    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    sheet.append(["Flight time", "Task Type"])
    sheet.append(["2026-06-01 23:58:00-00:03:00", "Spraying"])
    buf = io.BytesIO()
    wb.save(buf)

    parser = DJIExcelParser()
    result = parser.parse_enrichment(buf.getvalue())

    row = result.rows[0]
    assert row.started_at is not None
    assert row.ended_at is None
    assert "flight_time_crosses_midnight_ambiguous" in row.warnings
