"""The customer report PDF is rendered from the frozen snapshot alone
(docs/adr/0007-customer-report.md). These tests use a hand-made snapshot:
no database, no storage."""

import copy
import io

import pytest
from pypdf import PdfReader
from shapely.geometry import Polygon, mapping

from app.reports.pdf import fmt_duration, fmt_ha, fmt_percent, render_report_pdf

PARCEL = Polygon([(5.60, 52.50), (5.605, 52.50), (5.605, 52.503), (5.60, 52.503)])
COVERED = Polygon([(5.60, 52.50), (5.604, 52.50), (5.604, 52.503), (5.60, 52.503)])
UNCOVERED = Polygon([(5.604, 52.50), (5.605, 52.50), (5.605, 52.503), (5.604, 52.503)])


def _feature(layer: str, geometry) -> dict:
    return {"type": "Feature", "properties": {"layer": layer}, "geometry": mapping(geometry)}


def _snapshot() -> dict:
    return {
        "schema_version": 1,
        "report_id": "00000000-0000-0000-0000-000000000001",
        "version": 2,
        "generated_at": "2026-11-30T10:00:00+00:00",
        "generated_at_local": "30-11-2026 11:00",
        "time_zone": "Europe/Amsterdam",
        "organization": {"name": "Loonbedrijf De Vlieger"},
        "job": {
            "id": "00000000-0000-0000-0000-000000000002",
            "reference": "2026-041 Dronten <test & co>",
            "customer_name": "Maatschap Jansen",
            "property_name": "Kavel 12",
            "service_requested": "Bladbemesting",
            "planned_date": None,
            "first_flight_date": "2026-06-14",
            "last_flight_date": "2026-06-14",
        },
        "sections": {
            "flights": {
                "included": True,
                "items": [
                    {
                        "flight_id": "f1",
                        "flight_type": "application",
                        "flight_type_label": "Toepassing",
                        "local_date": "2026-06-14",
                        "local_start": "07:12",
                        "local_end": "07:31",
                        "aircraft": "DJI T50",
                        "source_format": "dji_kml",
                        "duration_seconds": 1140.0,
                        "covered_area_m2": 24000.0,
                        "application_volume_liters": 120.5,
                    },
                    {
                        "flight_id": "f2",
                        "flight_type": "application",
                        "flight_type_label": "Toepassing",
                        "local_date": "2026-06-14",
                        "local_start": None,
                        "local_end": None,
                        "aircraft": None,
                        "source_format": "dji_kml",
                        "duration_seconds": None,
                        "covered_area_m2": None,
                        "application_volume_liters": None,
                    },
                ],
                "totals": {
                    "flight_count": 2,
                    "application_flight_count": 2,
                    "total_duration_seconds": 1140.0,
                    "duration_known_count": 1,
                    "total_application_volume_liters": 120.5,
                    "volume_known_count": 1,
                    "first_local_date": "2026-06-14",
                    "last_local_date": "2026-06-14",
                },
            },
            "field": {
                "included": True,
                "property_name": "Kavel 12",
                "parcel_reference": None,
                "boundary": {
                    "version": 1,
                    "source_type": "imported",
                    "source_label": "Geïmporteerd",
                    "source_reference": "BRP 2026",
                    "area_m2": 112000.0,
                    "recorded_at": "2026-06-01T00:00:00+00:00",
                    "feature": _feature("parcel_boundary", PARCEL),
                },
            },
            "coverage": {
                "included": True,
                "status": "ok",
                "status_text": None,
                "method": "Dekking is berekend uit de vliegroute.",
                "application_flight_count": 2,
                "boundary_version": 1,
                "parcel_area_m2": 112000.0,
                "covered_m2": 89600.0,
                "coverage_percentage": 80.0,
                "uncovered_m2": 22400.0,
                "sprayed_outside_m2": 0.0,
                "overlap_m2": 350.0,
                "calculation_crs": "EPSG:32631",
                "algorithm_version": 1,
                "flights_without_coverage": 1,
                "map": {
                    "type": "FeatureCollection",
                    "features": [
                        _feature("parcel_covered", COVERED),
                        _feature("parcel_uncovered", UNCOVERED),
                        _feature("parcel_boundary", PARCEL),
                    ],
                },
            },
            "application": {
                "included": True,
                "document": "Plant protection product use records",
                "note": "Afschrift van de registratie.",
                "records": [
                    {
                        "record_id": "r1",
                        "start_time_local": "07:12",
                        "time_zone": "Europe/Amsterdam",
                        "missing_fields": ["authorisation_number"],
                        "missing_labels": ["Toelatingsnummer"],
                        "rows": [
                            {"field": "type_of_use", "value": "surface_area", "origin": None,
                             "origin_label": None, "label": "Soort gebruik"},
                            {"field": "product_name", "value": "Bladmest X", "origin": "entered_by_operator",
                             "origin_label": "Ingevoerd door uitvoerder", "label": "Middel"},
                            {"field": "authorisation_number", "value": None, "origin": None,
                             "origin_label": None, "label": "Toelatingsnummer"},
                            {"field": "application_date", "value": "2026-06-14",
                             "origin": "flight_data", "origin_label": "Uit vluchtgegevens", "label": "Datum"},
                            {"field": "dose_value", "value": 2.5, "origin": "entered_by_operator",
                             "origin_label": "Ingevoerd door uitvoerder", "label": "Dosering"},
                            {"field": "dose_unit", "value": "L/ha", "origin": "entered_by_operator",
                             "origin_label": "Ingevoerd door uitvoerder", "label": "Eenheid"},
                            {"field": "area_treated_ha", "value": 8.96,
                             "origin": "calculated_from_flight_data",
                             "origin_label": "Berekend uit vluchtgegevens", "label": "Oppervlakte"},
                        ],
                    }
                ],
            },
            "data_quality": {
                "included": True,
                "items": [{"code": "route_missing", "text": "Vlucht 14-06-2026: De vliegroute ontbreekt."}],
            },
        },
        "excluded_sections": [],
        "operator_note": "Rand langs de sloot bewust overgeslagen (bufferzone).",
        "disclaimer": "Dit rapport is geen verklaring dat de behandeling aan wet- en regelgeving voldoet.",
    }


def _text(pdf: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf))
    return "\n".join(page.extract_text() for page in reader.pages)


def test_renders_a_pdf_with_the_snapshot_values() -> None:
    pdf = render_report_pdf(_snapshot())
    assert pdf.startswith(b"%PDF")
    text = _text(pdf)
    assert "Behandelrapport" in text
    assert "Maatschap Jansen" in text
    assert "<test & co>" in text  # escaped markup, shown literally
    assert "11,20 ha" in text  # parcel area, Dutch decimal comma
    assert "80,0%" in text
    assert "Bladmest X" in text
    assert "2,5 L/ha" in text
    assert "Ingevoerd door uitvoerder" in text
    assert "Berekend uit vluchtgegevens" in text
    assert "bufferzone" in text
    assert "De vliegroute ontbreekt" in text
    assert "geen verklaring" in text


def test_missing_values_are_never_shown_as_zero() -> None:
    text = _text(render_report_pdf(_snapshot()))
    # The second flight has no duration/area/volume, the record no number.
    assert "niet beschikbaar" in text
    assert "niet ingevuld" in text
    # Totals say how many flights they cover instead of treating the gap as 0.
    assert "1 van 2 vluchten met bekende duur" in text


def test_rendering_is_deterministic() -> None:
    assert render_report_pdf(_snapshot()) == render_report_pdf(_snapshot())


def test_observations_are_numbered_in_the_table() -> None:
    snapshot = copy.deepcopy(_snapshot())
    snapshot["sections"]["observations"] = {
        "included": True,
        "note": "Waarnemingen die de uitvoerder heeft vastgesteld en ondertekend.",
        "items": [
            {
                "number": 1,
                "local_date": "2026-06-14",
                "local_time": "07:05",
                "category_label": "Schade",
                "severity_label": "Middel",
                "description": "Wildschade langs de sloot",
                "feature": {
                    "type": "Feature",
                    "properties": {"layer": "observation", "number": 1},
                    "geometry": {"type": "Point", "coordinates": [5.602, 52.501]},
                },
            },
            {
                "number": 2,
                "local_date": "2026-06-14",
                "local_time": "07:20",
                "category_label": "Water",
                "severity_label": None,
                "description": "Plas in de hoek",
                "feature": {
                    "type": "Feature",
                    "properties": {"layer": "observation", "number": 2},
                    "geometry": mapping(Polygon([(5.604, 52.502), (5.6045, 52.502), (5.6045, 52.5025)])),
                },
            },
        ],
    }
    text = _text(render_report_pdf(snapshot))
    assert "Waarnemingen" in text
    assert "Wildschade langs de sloot" in text
    assert "Plas in de hoek" in text
    assert "Waarneming" in text  # legend entry for the map markers


def test_excluded_sections_are_stated_not_silently_dropped() -> None:
    snapshot = copy.deepcopy(_snapshot())
    snapshot["sections"]["coverage"] = {"included": False}
    snapshot["excluded_sections"] = [{"section": "coverage", "title": "Dekking"}]
    text = _text(render_report_pdf(snapshot))
    assert "Perceeloppervlak" not in text
    assert "niet in dit rapport opgenomen: Dekking" in text


def test_coverage_not_calculated_explains_why() -> None:
    snapshot = copy.deepcopy(_snapshot())
    snapshot["sections"]["coverage"] = {
        "included": True,
        "status": "no_boundary",
        "status_text": "Het perceel heeft geen vastgelegde grens; de dekking is niet berekend.",
        "method": "x",
        "application_flight_count": 2,
        "boundary_version": None,
        "map": {"type": "FeatureCollection", "features": []},
    }
    snapshot["sections"]["field"]["boundary"] = None
    text = _text(render_report_pdf(snapshot))
    assert "geen vastgelegde grens" in text
    assert "0,00 ha" not in text


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), (0.0, "0,00 ha"), (125_000.0, "12,50 ha"), (12_345_678.0, "1.234,57 ha")],
)
def test_fmt_ha(value, expected) -> None:
    assert fmt_ha(value) == expected


def test_other_formats() -> None:
    assert fmt_percent(80.0) == "80,0%"
    assert fmt_percent(None) is None
    assert fmt_duration(59) == "59 s"
    assert fmt_duration(1140) == "19 min 00 s"
    assert fmt_duration(3900) == "1 u 05 min"
    assert fmt_duration(None) is None


def _photo_jpeg() -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (2400, 1200), (90, 140, 60)).save(out, format="JPEG")
    return out.getvalue()


def _with_photos() -> dict:
    snapshot = _snapshot()
    snapshot["sections"]["observations"] = {
        "included": True,
        "note": "",
        "items": [
            {
                "number": 1,
                "local_date": "2026-06-14",
                "local_time": "07:05",
                "category_label": "Schade",
                "severity_label": "Middel",
                "description": "Wildschade",
                "feature": {
                    "type": "Feature",
                    "properties": {"layer": "observation", "number": 1},
                    "geometry": {"type": "Point", "coordinates": [5.602, 52.501]},
                },
                "photos": [
                    {
                        "photo_id": "p1",
                        "sha256": "a" * 64,
                        "caption": "Langs de sloot",
                        "taken_local": "14-06-2026 07:04",
                        "distance_m": 13,
                    },
                    {
                        "photo_id": "p2",
                        "sha256": "b" * 64,
                        "caption": None,
                        "taken_local": None,
                        "distance_m": None,
                    },
                ],
            }
        ],
    }
    return snapshot


def test_photos_are_embedded_and_a_missing_one_is_named() -> None:
    import io

    from pypdf import PdfReader

    pdf = render_report_pdf(_with_photos(), {"a" * 64: _photo_jpeg()})
    reader = PdfReader(io.BytesIO(pdf))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "Langs de sloot" in text and "gemaakt 14-06-2026 07:04" in text
    assert "13 m van de vastgelegde plek" in text
    assert "foto niet beschikbaar" in text and "bbbbbbbbbbbb" in text
    assert sum(len(page.images) for page in reader.pages) == 1
    assert pdf == render_report_pdf(_with_photos(), {"a" * 64: _photo_jpeg()})


def test_prepared_photo_is_bounded_and_upright() -> None:
    from app.reports.pdf import PHOTO_MAX_EDGE_PX, prepare_photo

    data, width, height = prepare_photo(_photo_jpeg())
    assert max(width, height) == PHOTO_MAX_EDGE_PX and data[:2] == b"\xff\xd8"


def _two_aircraft() -> list[dict]:
    return [
        {
            "label": "T50-01",
            "make_model": "DJI Agras T50",
            "identifier": "SN-A",
            "flight_count": 1,
            "application_flight_count": 1,
            "duration_seconds": 1140.0,
            "duration_known_count": 1,
            "application_volume_liters": 120.5,
            "volume_known_count": 1,
        },
        {
            "label": None,
            "make_model": "DJI Agras T50",
            "identifier": "SN-B",
            "flight_count": 2,
            "application_flight_count": 2,
            "duration_seconds": 600.0,
            "duration_known_count": 1,
            "application_volume_liters": None,
            "volume_known_count": 0,
        },
    ]


def test_figures_per_aircraft_when_several_flew_the_job() -> None:
    snapshot = _snapshot()
    snapshot["sections"]["flights"]["aircraft"] = _two_aircraft()
    snapshot["sections"]["flights"]["unidentified_aircraft_flight_count"] = 1
    text = " ".join(_text(render_report_pdf(snapshot)).split())  # cells wrap
    assert "Uitgevoerd met 2 toestellen" in text
    assert "T50-01" in text and "SN-B" in text
    assert "geen naam in bestand" in text
    # A partial sum says over how many flights; no volume at all is
    # "niet beschikbaar" for drone B, never 0 L or "no application".
    assert "10 min 00 s (1 van 2)" in text
    assert "SN-B 2 10 min 00 s (1 van 2) niet beschikbaar" in text
    assert "0,0 L" not in text
    assert "1 vlucht zonder serienummer" in text
    # Pilot names are internal and never in the snapshot or the PDF.
    assert "piloot" not in text.lower()


def test_one_aircraft_or_an_old_snapshot_has_no_aircraft_table() -> None:
    one = _snapshot()
    one["sections"]["flights"]["aircraft"] = _two_aircraft()[:1]
    assert "toestellen" not in _text(render_report_pdf(one))
    # Snapshots before schema 4 have no aircraft list at all.
    assert "toestellen" not in _text(render_report_pdf(_snapshot()))
