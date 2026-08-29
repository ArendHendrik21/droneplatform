"""DJI SmartFarm/AGMS Excel "Team Task Data Report" adapter (ADR 0002).

Schema proven from a working converter reading real T50 exports
(docs/research/dji-agras-bronformaten.md §3): sheet name exactly `flight
record` (lowercase), columns `Flight time`, `Flight duration(min:sec)`,
`Task Type`, `Pliot Name` (DJI's own typo - not corrected on read),
`Aircraft name`, `Battery SN`. This is a proven minimum set, not necessarily
the complete real schema, so column matching is by name and tolerant of
unknown/missing columns (never fails just because DJI adds a column later).

Every row describes a separate flight - this file can enrich many Flights,
not one (app/flights/parsers/base.py EnrichmentFileParser).
"""

from datetime import UTC, datetime

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.base import EnrichmentFileParser, EnrichmentRow, ParsedEnrichmentData, ParserError
from app.flights.parsers.security import safe_open_xlsx_workbook
from app.flights.parsers.text_utils import sanitize_source_string

REQUIRED_SHEET_NAME = "flight record"

_FLIGHT_TIME_KEYS = ("Flight time",)
_DURATION_KEYS = ("Flight duration(min:sec)", "Flight duration (min:sec)")
_TASK_TYPE_KEYS = ("Task Type", "Task type")
# DJI's own typo ("Pliot Name") is the proven column name - kept as the first
# candidate; alternate spellings are tolerated in case a future export fixes it.
_PILOT_NAME_KEYS = ("Pliot Name", "Pilot Name", "PliotName", "PilotName")
_AIRCRAFT_NICKNAME_KEYS = ("Aircraft name", "Aircraft Name")
_BATTERY_SN_KEYS = ("Battery SN", "BatterySN", "Battery S/N")


def _first_present(row: dict[str, str], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        if key in row and row[key]:
            return row[key]
    return None


def _parse_duration_seconds(value: str) -> float | None:
    try:
        minutes_str, seconds_str = value.split(":", 1)
        return float(int(minutes_str) * 60 + int(seconds_str))
    except (ValueError, TypeError):
        return None


def _parse_flight_time(value: str) -> tuple[datetime | None, datetime | None, list[str]]:
    """"<date> <HH:MM:SS>-<HH:MM:SS>" - split on space, then the remainder on
    the first '-' (docs/research/dji-agras-bronformaten.md §3 parse rule).
    The end time inherits the start's date, which is wrong for a flight that
    crosses midnight; that case is detected and surfaced as a warning with
    ended_at left unset rather than silently applying a guessed date
    (ARCHITECTURE.md §2.4 - never invent a value the source didn't establish).

    Timezone assumption: the source carries no timezone indicator at all.
    Treated as UTC, the same assumption already made for KML gx:Track
    timestamps, purely so the two are comparable for matching (ADR 0002).
    """
    warnings: list[str] = []
    try:
        date_part, time_range = value.split(" ", 1)
        start_str, end_str = time_range.split("-", 1)
        start_naive = datetime.fromisoformat(f"{date_part}T{start_str}")
        end_time = datetime.fromisoformat(f"{date_part}T{end_str}").time()
    except (ValueError, TypeError):
        return None, None, ["unparseable_flight_time"]

    start_dt = start_naive.replace(tzinfo=UTC)

    if end_time < start_naive.time():
        warnings.append("flight_time_crosses_midnight_ambiguous")
        return start_dt, None, warnings

    end_dt = datetime.combine(start_dt.date(), end_time, tzinfo=UTC)
    return start_dt, end_dt, warnings


class DJIExcelParser(EnrichmentFileParser):
    source_format = SourceFormat.DJI_XLSX
    parser_version = "1"
    manufacturer_name = "DJI"

    def detect(self, filename: str, content: bytes) -> bool:
        if not filename.lower().endswith(".xlsx"):
            return False
        lowered = filename.lower()
        if "dji" in lowered or "agras" in lowered or "smartfarm" in lowered or "agms" in lowered:
            return True
        try:
            workbook = safe_open_xlsx_workbook(content)
        except ParserError:
            return False
        return REQUIRED_SHEET_NAME in workbook.sheetnames

    def parse_enrichment(self, content: bytes) -> ParsedEnrichmentData:
        workbook = safe_open_xlsx_workbook(content)
        if REQUIRED_SHEET_NAME not in workbook.sheetnames:
            raise ParserError(
                f"DJI Excel report does not contain the required {REQUIRED_SHEET_NAME!r} sheet"
            )
        sheet = workbook[REQUIRED_SHEET_NAME]
        rows_iter = sheet.iter_rows(values_only=True)

        try:
            header_row = next(rows_iter)
        except StopIteration:
            raise ParserError(f"{REQUIRED_SHEET_NAME!r} sheet has no header row") from None

        headers = [sanitize_source_string(str(cell)) if cell is not None else None for cell in header_row]

        rows: list[EnrichmentRow] = []

        for row_index, raw_values in enumerate(rows_iter):
            if all(v is None for v in raw_values):
                continue  # blank row - not a data row

            row: dict[str, str] = {}
            for header, cell in zip(headers, raw_values, strict=False):
                if header is None:
                    continue  # unknown/blank column header - ignore, don't fail
                cleaned = sanitize_source_string(str(cell)) if cell is not None else None
                if cleaned is not None:
                    row[header] = cleaned

            row_warnings: list[str] = []

            started_at = ended_at = None
            flight_time_raw = _first_present(row, _FLIGHT_TIME_KEYS)
            if flight_time_raw:
                started_at, ended_at, parse_warnings = _parse_flight_time(flight_time_raw)
                row_warnings.extend(parse_warnings)
            else:
                row_warnings.append("flight_time_missing")

            duration_seconds = None
            duration_raw = _first_present(row, _DURATION_KEYS)
            if duration_raw:
                duration_seconds = _parse_duration_seconds(duration_raw)
                if duration_seconds is None:
                    row_warnings.append("unparseable_flight_duration")

            rows.append(
                EnrichmentRow(
                    row_index=row_index,
                    started_at=started_at,
                    ended_at=ended_at,
                    duration_seconds=duration_seconds,
                    task_type=_first_present(row, _TASK_TYPE_KEYS),
                    pilot_name=_first_present(row, _PILOT_NAME_KEYS),
                    aircraft_nickname=_first_present(row, _AIRCRAFT_NICKNAME_KEYS),
                    battery_serial_number=_first_present(row, _BATTERY_SN_KEYS),
                    raw_row_data=row,
                    warnings=row_warnings,
                )
            )

        if not rows:
            # Mirrors GenericKmlFlightParser's "KML contains no Placemark
            # elements" precedent: a source with structurally nothing to
            # process is a parse failure, not a silent no-op success.
            raise ParserError(f"{REQUIRED_SHEET_NAME!r} sheet contains no data rows")

        return ParsedEnrichmentData(
            source_format=self.source_format,
            parser_version=self.parser_version,
            manufacturer=self.manufacturer_name,
            rows=rows,
        )
