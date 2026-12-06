"""Render a customer report snapshot to PDF (docs/adr/0007-customer-report.md).

Input is the frozen snapshot only (app.reports.snapshot) - no database, no
network - so the PDF shows exactly what the web preview shows, and the same
snapshot always renders the same bytes (ReportLab's invariant mode: no
creation timestamp or random document id in the file).

The map is drawn as vectors from the snapshot's GeoJSON, projected into the
parcel's UTM zone so shapes and the scale bar are true to size. There is no
background map: tiles would need a network call from the worker and carry
their own licence terms, and the report's claim is about the parcel and the
treated area, not the surroundings.
"""

import io
import math
from collections.abc import Iterable
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from PIL import ImageOps
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import FILL_EVEN_ODD, Canvas
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus import Image as FlowImage
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.geospatial.crs import reproject, select_calculation_crs

UNAVAILABLE = "niet beschikbaar"
NOT_FILLED = "niet ingevuld"

INK = colors.HexColor("#1F2933")
MUTED = colors.HexColor("#616E7C")
RULE = colors.HexColor("#D9DEE3")
PANEL = colors.HexColor("#F4F6F8")

LAYER_STYLE: dict[str, dict] = {
    "parcel_uncovered": {"fill": colors.HexColor("#F2C14E"), "label": "Niet behandeld binnen perceel"},
    "parcel_covered": {"fill": colors.HexColor("#7FB685"), "label": "Behandeld binnen perceel"},
    "sprayed_outside": {"fill": colors.HexColor("#B07AA1"), "label": "Behandeld buiten perceel"},
    "parcel_boundary": {"stroke": INK, "label": "Perceelgrens"},
    "observation": {"marker": INK, "label": "Waarneming"},
}
# Gaps are drawn over the covered area, true to scale: a strip wide enough to
# print is visible; seams narrower than a printed line are not drawn wider
# than they are (the figures below the map count every square metre).
LAYER_ORDER = ("parcel_covered", "parcel_uncovered", "sprayed_outside", "parcel_boundary", "observation")

_base = getSampleStyleSheet()
STYLES = {
    "title": ParagraphStyle("title", parent=_base["Title"], fontName="Helvetica-Bold", fontSize=18,
                            leading=22, alignment=TA_LEFT, textColor=INK, spaceAfter=2),
    "subtitle": ParagraphStyle("subtitle", parent=_base["Normal"], fontName="Helvetica", fontSize=11,
                               leading=14, textColor=MUTED, spaceAfter=10),
    "h2": ParagraphStyle("h2", parent=_base["Heading2"], fontName="Helvetica-Bold", fontSize=12,
                         leading=15, textColor=INK, spaceBefore=12, spaceAfter=6),
    "body": ParagraphStyle("body", parent=_base["Normal"], fontName="Helvetica", fontSize=9.5,
                           leading=13, textColor=INK),
    "small": ParagraphStyle("small", parent=_base["Normal"], fontName="Helvetica", fontSize=8,
                            leading=10.5, textColor=MUTED),
    "cell": ParagraphStyle("cell", parent=_base["Normal"], fontName="Helvetica", fontSize=8.5,
                           leading=11, textColor=INK),
    "cell_head": ParagraphStyle("cell_head", parent=_base["Normal"], fontName="Helvetica-Bold",
                                fontSize=8.5, leading=11, textColor=INK),
    "cell_muted": ParagraphStyle("cell_muted", parent=_base["Normal"], fontName="Helvetica-Oblique",
                                 fontSize=8.5, leading=11, textColor=MUTED),
}


# --- formatting (Dutch conventions, SI stored -> presentation units) -------

def _decimal(value: float, places: int) -> str:
    text = f"{value:,.{places}f}"
    return text.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")


def fmt_ha(m2: float | None) -> str | None:
    return None if m2 is None else f"{_decimal(m2 / 10_000, 2)} ha"


def fmt_percent(value: float | None) -> str | None:
    return None if value is None else f"{_decimal(value, 1)}%"


def fmt_litres(value: float | None) -> str | None:
    return None if value is None else f"{_decimal(value, 1)} L"


def fmt_duration(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    total = int(round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} u {minutes:02d} min"
    if minutes:
        return f"{minutes} min {secs:02d} s"
    return f"{secs} s"


def fmt_date(iso: str | None) -> str | None:
    if not iso:
        return None
    year, month, day = iso[:10].split("-")
    return f"{day}-{month}-{year}"


def _number(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return _decimal(float(value), 3).rstrip("0").rstrip(",")
    return str(value)


# --- small building blocks -------------------------------------------------

def _p(text: str, style: str = "body") -> Paragraph:
    return Paragraph(escape(text), STYLES[style])


def _value_cell(text: str | None, missing: str = UNAVAILABLE) -> Paragraph:
    if text is None or text == "":
        return Paragraph(escape(missing), STYLES["cell_muted"])
    return Paragraph(escape(text), STYLES["cell"])


def _key_value_table(rows: Iterable[tuple[str, str | None]], *, missing: str = UNAVAILABLE) -> Table:
    data = [[Paragraph(escape(k), STYLES["cell_head"]), _value_cell(v, missing)] for k, v in rows]
    table = Table(data, colWidths=[55 * mm, 115 * mm], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return table


def _grid_table(header: list[str], rows: list[list[Paragraph]], widths: list[float]) -> Table:
    data = [[Paragraph(escape(h), STYLES["cell_head"]) for h in header], *rows]
    table = Table(data, colWidths=widths, hAlign="LEFT", repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, 0), PANEL),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


# --- map -------------------------------------------------------------------

def _nice_scale_length(span_m: float) -> float:
    target = span_m / 4
    for candidate in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if candidate >= target:
            return float(candidate)
    return float(10 ** math.ceil(math.log10(target)))


class MapFlowable(Flowable):
    """Vector map of the report's GeoJSON layers, true to scale."""

    def __init__(self, features: list[dict], width: float, height: float) -> None:
        super().__init__()
        self.width = width
        self.height = height
        # (layer, geometry in metres, feature properties), in drawing order.
        self._layers: list[tuple[str, BaseGeometry, dict]] = []
        geometries = [shape(f["geometry"]) for f in features]
        if not geometries:
            return
        epsg = select_calculation_crs(unary_union(geometries))
        for layer in LAYER_ORDER:
            for feature in features:
                if feature["properties"]["layer"] == layer:
                    self._layers.append(
                        (layer, reproject(shape(feature["geometry"]), epsg), feature["properties"])
                    )

    @property
    def layers(self) -> list[str]:
        return list(dict.fromkeys(name for name, _, _ in self._layers))

    def wrap(self, avail_width: float, avail_height: float) -> tuple[float, float]:
        return self.width, self.height

    def _draw_observation(self, geometry: BaseGeometry, properties: dict, to_page) -> None:
        canvas = self.canv
        label = str(properties.get("number", ""))
        if geometry.geom_type == "Point":
            x, y = to_page(geometry.x, geometry.y)
        else:
            for polygon in getattr(geometry, "geoms", [geometry]):
                path = canvas.beginPath()
                coords = list(polygon.exterior.coords)
                path.moveTo(*to_page(*coords[0]))
                for point in coords[1:]:
                    path.lineTo(*to_page(*point))
                path.close()
                canvas.setStrokeColor(INK)
                canvas.setLineWidth(1)
                canvas.setDash(3, 2)
                canvas.drawPath(path, stroke=1, fill=0)
                canvas.setDash()
            point = geometry.representative_point()
            x, y = to_page(point.x, point.y)
        canvas.setFillColor(colors.white)
        canvas.setStrokeColor(INK)
        canvas.setLineWidth(1)
        canvas.circle(x, y, 6, stroke=1, fill=1)
        canvas.setFillColor(INK)
        canvas.setFont("Helvetica-Bold", 7)
        canvas.drawCentredString(x, y - 2.4, label)

    def draw(self) -> None:
        canvas = self.canv
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.5)
        canvas.rect(0, 0, self.width, self.height, stroke=1, fill=0)
        if not self._layers:
            return
        minx, miny, maxx, maxy = unary_union([g for _, g, _ in self._layers]).bounds
        span_x, span_y = max(maxx - minx, 1.0), max(maxy - miny, 1.0)
        pad = 8 * mm
        scale = min((self.width - 2 * pad) / span_x, (self.height - 2 * pad) / span_y)
        off_x = (self.width - span_x * scale) / 2
        off_y = (self.height - span_y * scale) / 2

        def to_page(x: float, y: float) -> tuple[float, float]:
            return off_x + (x - minx) * scale, off_y + (y - miny) * scale

        for layer, geometry, properties in self._layers:
            style = LAYER_STYLE[layer]
            if layer == "observation":
                self._draw_observation(geometry, properties, to_page)
                continue
            polygons = getattr(geometry, "geoms", [geometry])
            for polygon in polygons:
                if polygon.geom_type != "Polygon":
                    continue
                path = canvas.beginPath()
                for ring in (polygon.exterior, *polygon.interiors):
                    coords = list(ring.coords)
                    path.moveTo(*to_page(*coords[0]))
                    for point in coords[1:]:
                        path.lineTo(*to_page(*point))
                    path.close()
                if "fill" in style:
                    canvas.setFillColor(style["fill"])
                    canvas.drawPath(path, stroke=0, fill=1, fillMode=FILL_EVEN_ODD)
                else:
                    canvas.setStrokeColor(style["stroke"])
                    canvas.setLineWidth(1.2)
                    canvas.drawPath(path, stroke=1, fill=0)

        # Scale bar, bottom left.
        length_m = _nice_scale_length(span_x)
        bar = length_m * scale
        x0, y0 = 6 * mm, 5 * mm
        canvas.setStrokeColor(INK)
        canvas.setLineWidth(1)
        canvas.line(x0, y0, x0 + bar, y0)
        canvas.line(x0, y0 - 1.5, x0, y0 + 1.5)
        canvas.line(x0 + bar, y0 - 1.5, x0 + bar, y0 + 1.5)
        canvas.setFillColor(INK)
        canvas.setFont("Helvetica", 7)
        canvas.drawString(x0, y0 + 3, f"{int(length_m)} m")

        # North arrow, top right (UTM grid north).
        nx, ny = self.width - 7 * mm, self.height - 12 * mm
        path = canvas.beginPath()
        path.moveTo(nx, ny + 7 * mm)
        path.lineTo(nx - 2 * mm, ny)
        path.lineTo(nx + 2 * mm, ny)
        path.close()
        canvas.drawPath(path, stroke=0, fill=1)
        canvas.drawCentredString(nx, ny - 3.5 * mm, "N")


def _legend(layers: list[str]) -> list[Table]:
    cells = []
    for layer in layers:
        style = LAYER_STYLE[layer]
        swatch = Table([[""]], colWidths=[4 * mm], rowHeights=[3 * mm])
        if "fill" in style:
            swatch_style = [("BACKGROUND", (0, 0), (-1, -1), style["fill"])]
        elif "stroke" in style:
            swatch_style = [("BOX", (0, 0), (-1, -1), 1.2, style["stroke"])]
        else:
            swatch_style = [("BOX", (0, 0), (-1, -1), 1, style["marker"])]
        swatch.setStyle(TableStyle(swatch_style))
        cells.extend([swatch, Paragraph(escape(style["label"]), STYLES["small"])])
    # Wrap the legend over as many rows as the text width needs.
    rows: list[list] = [[]]
    widths_by_row: list[list[float]] = [[]]
    limit = 170 * mm
    for index, layer in enumerate(layers):
        label_width = stringWidth(LAYER_STYLE[layer]["label"], "Helvetica", 8) + 6 * mm
        if widths_by_row[-1] and sum(widths_by_row[-1]) + 5 * mm + label_width > limit:
            rows.append([])
            widths_by_row.append([])
        rows[-1].extend(cells[2 * index : 2 * index + 2])
        widths_by_row[-1].extend([5 * mm, label_width])
    tables = []
    for row, row_widths in zip(rows, widths_by_row, strict=True):
        table = Table([row], colWidths=row_widths, hAlign="LEFT")
        table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        tables.append(table)
    return tables


def _header(snapshot: dict) -> list:
    job = snapshot["job"]
    dates = None
    first, last = fmt_date(job["first_flight_date"]), fmt_date(job["last_flight_date"])
    if first and last:
        dates = first if first == last else f"{first} t/m {last}"
        if job.get("flight_dates_from_file_name"):
            dates += " (volgens bestandsnaam van de drone)"
    return [
        _p("Behandelrapport", "title"),
        _p(f"Opdracht {job['reference']}", "subtitle"),
        _key_value_table(
            [
                ("Opdrachtgever", job["customer_name"]),
                ("Perceel", job["property_name"]),
                ("Dienst", job["service_requested"]),
                ("Geplande datum", fmt_date(job["planned_date"])),
                ("Uitgevoerd op", dates),
                ("Uitvoerder", snapshot["organization"]["name"]),
                ("Rapport", f"versie {snapshot['version']}, opgesteld {snapshot['generated_at_local']}"),
            ]
        ),
    ]


def _map_block(features: list[dict]) -> list:
    if not features:
        return []
    width = 170 * mm
    flowable = MapFlowable(features, width, 95 * mm)
    return [flowable, Spacer(1, 2 * mm), *_legend(flowable.layers)]


def _coverage(section: dict, extra: list[dict]) -> list:
    story: list = [_p("Dekking", "h2")]
    if section.get("covered_m2") is None:
        story.append(_p(section.get("status_text") or "De dekking is niet berekend."))
        story.extend(_map_block(section["map"]["features"] + extra))
        return story
    story.extend(_map_block(section["map"]["features"] + extra))
    story.append(Spacer(1, 3 * mm))
    covered = fmt_ha(section["covered_m2"])
    percent = fmt_percent(section["coverage_percentage"])
    story.append(
        _key_value_table(
            [
                ("Perceeloppervlak", fmt_ha(section["parcel_area_m2"])),
                ("Behandeld binnen perceel", f"{covered} ({percent} van het perceel)"),
                ("Niet behandeld binnen perceel", fmt_ha(section["uncovered_m2"])),
                ("Behandeld buiten perceel", fmt_ha(section["sprayed_outside_m2"])),
                ("Meer dan eens behandeld", fmt_ha(section["overlap_m2"])),
                ("Toepassingsvluchten", str(section["application_flight_count"])),
            ]
        )
    )
    story.append(Spacer(1, 2 * mm))
    story.append(
        _p(
            f"{section['method']} Rekenstelsel {section['calculation_crs']}, "
            f"methode versie {section['algorithm_version']}, "
            f"perceelgrens versie {section['boundary_version']}.",
            "small",
        )
    )
    return story


def _field(section: dict, *, draw_map: bool, extra: list[dict]) -> list:
    story: list = [_p("Perceel", "h2")]
    boundary = section.get("boundary")
    rows = [
        ("Naam", section.get("property_name")),
        ("Perceelreferentie", section.get("parcel_reference")),
        ("Oppervlakte volgens perceelgrens", fmt_ha(boundary["area_m2"]) if boundary else None),
        (
            "Herkomst perceelgrens",
            (
                f"{boundary['source_label']}"
                + (f" ({boundary['source_reference']})" if boundary.get("source_reference") else "")
                + f", versie {boundary['version']}"
            )
            if boundary
            else None,
        ),
    ]
    story.append(_key_value_table(rows))
    if draw_map and boundary:
        story.append(Spacer(1, 3 * mm))
        story.extend(_map_block([boundary["feature"], *extra]))
    return [KeepTogether(story)]


def _flights(section: dict) -> list:
    story: list = [_p("Vluchten", "h2")]
    items = section["items"]
    if not items:
        story.append(_p("Er zijn geen vluchten aan deze opdracht gekoppeld."))
        return story
    rows = []
    for item in items:
        times = None
        if item["local_start"]:
            times = item["local_start"] + (f"-{item['local_end']}" if item["local_end"] else "")
            if item.get("time_source") == "file_name_unverified":
                times += " *"
        rows.append(
            [
                _value_cell(fmt_date(item["local_date"])),
                _value_cell(times),
                _value_cell(item["flight_type_label"]),
                _value_cell(item["aircraft"]),
                _value_cell(fmt_duration(item["duration_seconds"])),
                _value_cell(fmt_ha(item["covered_area_m2"])),
                _value_cell(fmt_litres(item["application_volume_liters"])),
            ]
        )
    story.append(
        _grid_table(
            ["Datum", "Tijd", "Soort", "Toestel", "Duur", "Oppervlak", "Volume"],
            rows,
            [20 * mm, 20 * mm, 20 * mm, 38 * mm, 22 * mm, 25 * mm, 25 * mm],
        )
    )
    totals = section["totals"]
    parts = [f"{totals['flight_count']} vlucht{'en' if totals['flight_count'] != 1 else ''}"]
    if totals["total_duration_seconds"] is not None:
        duration = fmt_duration(totals["total_duration_seconds"])
        known = totals["duration_known_count"]
        parts.append(
            f"totale duur {duration}"
            + (
                ""
                if known == totals["flight_count"]
                else f" ({known} van {totals['flight_count']} vluchten met bekende duur)"
            )
        )
    if totals["total_application_volume_liters"] is not None:
        volume = fmt_litres(totals["total_application_volume_liters"])
        known = totals["volume_known_count"]
        parts.append(
            f"totaal volume {volume}"
            + (
                ""
                if known == totals["application_flight_count"]
                else f" ({known} van {totals['application_flight_count']} "
                "toepassingsvluchten met bekend volume)"
            )
        )
    story.append(Spacer(1, 2 * mm))
    footnote = "; ".join(parts) + ". Oppervlak per vlucht is berekend uit de vliegroute."
    if any(i.get("time_source") == "file_name_unverified" for i in items):
        footnote += " * Tijd uit de bestandsnaam van de drone; de tijdzone daarvan is niet bevestigd."
    story.append(_p(footnote, "small"))
    story.extend(_aircraft(section))
    return story


def _known_of(text: str | None, known: int, total: int) -> str | None:
    """A sum over some flights says over how many (missing is not zero)."""
    if text is None or known == total:
        return text
    return f"{text} ({known} van {total})"


def _aircraft(section: dict) -> list:
    """Figures per drone when more than one flew the job (schema 4,
    docs/adr/0018-multi-aircraft-jobs.md). Older snapshots have no list."""
    aircraft = section.get("aircraft") or []
    unidentified = section.get("unidentified_aircraft_flight_count") or 0
    if len(aircraft) < 2 and not (aircraft and unidentified):
        return []
    rows = []
    for row in aircraft:
        rows.append(
            [
                _value_cell(row["label"], missing="geen naam in bestand"),
                _value_cell(row["make_model"]),
                _value_cell(row["identifier"]),
                _value_cell(str(row["flight_count"])),
                _value_cell(
                    _known_of(
                        fmt_duration(row["duration_seconds"]),
                        row["duration_known_count"],
                        row["flight_count"],
                    )
                ),
                (
                    _value_cell(
                        _known_of(
                            fmt_litres(row["application_volume_liters"]),
                            row["volume_known_count"],
                            row["application_flight_count"],
                        )
                    )
                    if row["application_flight_count"]
                    else _value_cell(None, missing="geen toepassingsvlucht")
                ),
            ]
        )
    story: list = [
        Spacer(1, 3 * mm),
        _p(f"Uitgevoerd met {len(aircraft)} toestellen", "body"),
        Spacer(1, 1 * mm),
        _grid_table(
            ["Toestel", "Type", "Serienummer", "Vluchten", "Duur", "Volume"],
            rows,
            [32 * mm, 30 * mm, 38 * mm, 18 * mm, 26 * mm, 26 * mm],
        ),
    ]
    if unidentified:
        story.append(Spacer(1, 1 * mm))
        story.append(
            _p(
                f"{unidentified} vlucht{'en' if unidentified != 1 else ''} zonder serienummer in het "
                "bronbestand; niet aan een toestel toegewezen.",
                "small",
            )
        )
    return story


_TYPE_OF_USE = {
    "surface_area": "Behandeling van oppervlakten (bijlage, deel A)",
}


def _record_rows(record: dict) -> list[tuple[str, str | None, str | None]]:
    cells = {row["field"]: row for row in record["rows"]}

    def value(name: str) -> object:
        return cells[name]["value"] if name in cells else None

    def origin(name: str) -> str | None:
        return cells[name]["origin_label"] if name in cells else None

    def joined(value_name: str, unit_name: str) -> str | None:
        number = _number(value(value_name))
        unit = value(unit_name)
        if number is None:
            return None
        return f"{number} {unit}" if unit else number

    start = record.get("start_time_local")
    area_number = value("area_treated_ha")
    area = f"{_decimal(float(area_number), 2)} ha" if area_number is not None else None
    return [
        ("Soort gebruik", _TYPE_OF_USE.get(value("type_of_use"), value("type_of_use")), None),
        ("Middel", _number(value("product_name")), origin("product_name")),
        ("Toelatingsnummer", _number(value("authorisation_number")), origin("authorisation_number")),
        ("Datum", fmt_date(value("application_date")), origin("application_date")),
        ("Starttijd", f"{start} ({record['time_zone']})" if start else None, origin("started_at")),
        ("Dosering", joined("dose_value", "dose_unit"), origin("dose_value")),
        ("Perceelreferentie", _number(value("parcel_reference")), origin("parcel_reference")),
        ("Behandelde oppervlakte", area, origin("area_treated_ha")),
        ("Gewas", _number(value("crop_name")), origin("crop_name")),
        ("EPPO-code gewas", _number(value("crop_eppo_code")), origin("crop_eppo_code")),
        ("Groeistadium (BBCH)", _number(value("growth_stage_bbch")), origin("growth_stage_bbch")),
        ("Apparatuur", _number(value("equipment")), origin("equipment")),
        (
            "Toegepaste hoeveelheid",
            joined("quantity_applied_value", "quantity_applied_unit"),
            origin("quantity_applied_value"),
        ),
    ]


def _application(section: dict) -> list:
    story: list = [_p("Registratie gewasbescherming", "h2")]
    records = section["records"]
    if not records:
        story.append(_p("Voor deze opdracht is geen registratie vastgelegd."))
        return story
    story.append(_p(section["note"], "small"))
    for index, record in enumerate(records, start=1):
        rows = []
        for label, text, origin in _record_rows(record):
            rows.append(
                [
                    Paragraph(escape(label), STYLES["cell_head"]),
                    _value_cell(text, NOT_FILLED),
                    _value_cell(origin, "") if origin else Paragraph("", STYLES["cell"]),
                ]
            )
        title = f"Registratie {index}" if len(records) > 1 else None
        block: list = []
        if title:
            block.append(_p(title, "cell_head"))
            block.append(Spacer(1, 1 * mm))
        block.append(_grid_table(["Gegeven", "Waarde", "Herkomst"], rows, [50 * mm, 70 * mm, 50 * mm]))
        block.append(Spacer(1, 3 * mm))
        story.append(KeepTogether(block))
    return story


PHOTO_MAX_EDGE_PX = 1600
PHOTO_WIDTH = 80 * mm
PHOTO_MAX_HEIGHT = 70 * mm


def prepare_photo(content: bytes) -> tuple[bytes, int, int]:
    """Upright, RGB, at most PHOTO_MAX_EDGE_PX on the long edge, as JPEG.
    Deterministic for the same input (docs/adr/0016)."""
    with PILImage.open(io.BytesIO(content)) as image:
        upright = ImageOps.exif_transpose(image).convert("RGB")
        upright.thumbnail((PHOTO_MAX_EDGE_PX, PHOTO_MAX_EDGE_PX))
        out = io.BytesIO()
        upright.save(out, format="JPEG", quality=82, optimize=False)
        return out.getvalue(), upright.width, upright.height


def _photo_caption(number: int, photo: dict) -> str:
    parts = [f"Nr. {number}"]
    if photo.get("caption"):
        parts.append(photo["caption"])
    if photo.get("taken_local"):
        parts.append(f"gemaakt {photo['taken_local']}")
    if photo.get("distance_m") is not None:
        parts.append(f"{photo['distance_m']} m van de vastgelegde plek")
    return " · ".join(parts)


def _observation_photos(items: list, photos: dict[str, bytes] | None) -> list:
    story: list = []
    for item in items:
        for photo in item.get("photos", []):
            prepared = (photos or {}).get(photo["sha256"])
            block: list = []
            if prepared is None:
                block.append(
                    _p(
                        f"{_photo_caption(item['number'], photo)}: foto niet beschikbaar "
                        f"(controlegetal {photo['sha256'][:12]}…).",
                        "small",
                    )
                )
            else:
                data, width, height = prepare_photo(prepared)
                scale = min(PHOTO_WIDTH / width, PHOTO_MAX_HEIGHT / height)
                block.append(
                    FlowImage(io.BytesIO(data), width=width * scale, height=height * scale, hAlign="LEFT")
                )
                block.append(_p(_photo_caption(item["number"], photo), "small"))
            block.append(Spacer(1, 3 * mm))
            story.append(KeepTogether(block))
    if story:
        story.insert(0, Spacer(1, 3 * mm))
        story.insert(1, Paragraph("<b>Foto's bij de waarnemingen</b>", STYLES["body"]))
    return story


def _observations(section: dict, photos: dict[str, bytes] | None = None) -> list:
    story: list = [_p("Waarnemingen", "h2")]
    items = section["items"]
    if not items:
        story.append(_p("Bij deze opdracht zijn geen waarnemingen vastgelegd."))
        return story
    story.append(_p(section["note"], "small"))
    story.append(Spacer(1, 1 * mm))
    rows = [
        [
            _value_cell(str(item["number"])),
            _value_cell(f"{fmt_date(item['local_date'])} {item['local_time']}"),
            _value_cell(item["category_label"]),
            _value_cell(item["severity_label"], ""),
            _value_cell(item["description"]),
        ]
        for item in items
    ]
    story.append(
        _grid_table(
            ["Nr.", "Gezien op", "Soort", "Ernst", "Omschrijving"],
            rows,
            [10 * mm, 28 * mm, 24 * mm, 16 * mm, 92 * mm],
        )
    )
    story.extend(_observation_photos(items, photos))
    return story


def _note(text: str) -> list:
    return [
        _p("Opmerking van de uitvoerder", "h2"),
        _p(text),
        Spacer(1, 1 * mm),
        _p("Deze tekst is door de uitvoerder zelf geschreven.", "small"),
    ]


def _data_quality(section: dict | None, excluded: list[dict]) -> list:
    story: list = []
    items = section["items"] if section and section.get("included") else None
    if items is not None or excluded:
        story.append(_p("Datakwaliteit en beperkingen", "h2"))
    if items is not None:
        if items:
            for item in items:
                story.append(Paragraph("&bull; " + escape(item["text"]), STYLES["body"]))
        else:
            story.append(_p("Geen meldingen bij de gegevens van deze opdracht."))
    if excluded:
        titles = ", ".join(e["title"] for e in excluded)
        story.append(Spacer(1, 2 * mm))
        story.append(_p(f"Op verzoek van de uitvoerder niet in dit rapport opgenomen: {titles}."))
    return story


def _numbered_canvas(snapshot: dict) -> type[Canvas]:
    left = f"{snapshot['organization']['name']}  ·  opdracht {snapshot['job']['reference']}"
    right_prefix = f"Behandelrapport versie {snapshot['version']}  ·  pagina"

    class _Numbered(Canvas):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            self._pages: list[dict] = []

        def showPage(self) -> None:  # noqa: N802 - ReportLab API
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self) -> None:
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self.setFont("Helvetica", 7.5)
                self.setFillColor(MUTED)
                self.drawString(20 * mm, 12 * mm, left)
                page = f"{right_prefix} {self._pageNumber} van {total}"
                self.drawRightString(A4[0] - 20 * mm, 12 * mm, page)
                super().showPage()
            super().save()

    return _Numbered


def render_report_pdf(snapshot: dict, photos: dict[str, bytes] | None = None) -> bytes:
    """photos: original photo bytes by SHA-256, checked by the caller; a photo
    in the snapshot without bytes is named as not available."""
    sections = snapshot["sections"]
    story: list = _header(snapshot)

    coverage = sections.get("coverage", {})
    field = sections.get("field", {})
    observations = sections.get("observations", {})
    marks = [i["feature"] for i in observations.get("items", [])] if observations.get("included") else []
    if coverage.get("included"):
        story.extend(_coverage(coverage, marks))
    if field.get("included"):
        story.extend(_field(field, draw_map=not coverage.get("included"), extra=marks))
    if observations.get("included"):
        story.extend(_observations(observations, photos))
    if sections.get("flights", {}).get("included"):
        story.extend(_flights(sections["flights"]))
    if sections.get("application", {}).get("included"):
        story.extend(_application(sections["application"]))
    if snapshot.get("operator_note"):
        story.extend(_note(snapshot["operator_note"]))
    story.extend(_data_quality(sections.get("data_quality"), snapshot.get("excluded_sections", [])))
    story.append(Spacer(1, 6 * mm))
    story.append(_p(snapshot["disclaimer"], "small"))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=f"Behandelrapport {snapshot['job']['reference']} versie {snapshot['version']}",
        author=snapshot["organization"]["name"],
        invariant=1,
    )
    doc.build(story, canvasmaker=_numbered_canvas(snapshot))
    return buffer.getvalue()
