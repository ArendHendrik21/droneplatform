"""scripts/synthetic_flights.py: generated files are read by the real parsers
in the verified vendor formats, are always marked synthetic, and match the
ground truth in their manifest."""

import importlib.util
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from shapely.geometry import Polygon

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.registry import parse_flight_source
from app.geospatial.coverage import analyze_coverage

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


cli = _load("generate_synthetic_flights")
sf = cli.sf

START = datetime(2026, 5, 12, 8, 30, tzinfo=ZoneInfo("Europe/Amsterdam"))
PLAN = sf.SprayPlan(route_spacing_m=7.0, speed_m_s=6.0, dose_l_per_ha=20.0, tank_l=40.0)


@pytest.fixture(scope="module")
def generated(tmp_path_factory) -> tuple[Path, dict]:
    out = tmp_path_factory.mktemp("synth")
    parcels = json.loads(cli.DEFAULT_PARCELS.read_text(encoding="utf-8"))
    manifests = cli.generate(parcels_geojson=parcels, out_dir=out, start=START, plan=PLAN, seed=7)
    assert len(manifests) == 1
    return next(p for p in out.iterdir() if p.is_dir()), manifests[0]


def test_dji_files_parse_as_agms_exports(generated):
    folder, manifest = generated
    dji_files = sorted(folder.glob("SYNTH Agras T50_*.kml"))
    assert len(dji_files) == len(manifest["flights"]) > 1

    total_l = 0.0
    for path, truth in zip(dji_files, manifest["flights"], strict=True):
        source_format, parsed = parse_flight_source(path.name, path.read_bytes())
        assert source_format == SourceFormat.DJI_KML
        assert parsed.swath_width_m == pytest.approx(7.0)
        assert parsed.duration_seconds == pytest.approx(truth["flight_time_s"], abs=0.1)
        assert parsed.application_volume_liters == pytest.approx(truth["spray_amount_l"], abs=0.001)
        # One tank per flight, give or take the ±2 % dosing noise.
        assert parsed.application_volume_liters <= PLAN.tank_l * 1.021
        assert parsed.route_geometry is not None
        assert "start_time_from_filename_timezone_unverified" in parsed.warnings
        total_l += parsed.application_volume_liters
    assert total_l == pytest.approx(manifest["total_spray_l"], abs=0.01)


def test_dji_filename_stamp_uses_the_configured_zone(generated):
    folder, manifest = generated
    first = sorted(folder.glob("SYNTH Agras T50_*.kml"))[0]
    _, parsed = parse_flight_source(first.name, first.read_bytes())
    # 08:30 CEST = 06:30 UTC = 14:30 in UTC+8, the default file-name zone.
    assert parsed.task_metadata["filename_timestamp"] == "2026-05-12T14:30:00"
    assert manifest["flights"][0]["started_at_utc"] == "2026-05-12T06:30:00+00:00"


def test_xag_file_carries_the_parcel_and_covers_it(generated):
    folder, manifest = generated
    xag = next(folder.glob("SYNTH_xag_*.kml"))
    source_format, parsed = parse_flight_source(xag.name, xag.read_bytes())
    assert source_format == SourceFormat.XAG_KML
    assert parsed.application_dosage_unit == "L/ha"
    assert parsed.application_dosage_value == pytest.approx(PLAN.dose_l_per_ha, rel=0.03)

    coverage = analyze_coverage(
        route_geometry_wgs84=parsed.route_geometry,
        field_boundary_geometry_wgs84=parsed.field_boundary_geometry,
        swath_width_m=parsed.swath_width_m,
    )
    assert coverage.field_area_m2 == pytest.approx(manifest["parcel_area_m2"], rel=0.001)
    # Perimeter pass + sweep lines leave only the mitred corners uncovered.
    assert 95.0 <= coverage.coverage_percentage <= 100.0


def test_every_file_is_marked_synthetic(generated):
    folder, manifest = generated
    assert manifest["synthetic"] is True
    for path in folder.glob("*.kml"):
        text = path.read_text(encoding="utf-8")
        assert sf.SYNTHETIC_MARKER in text
        assert "SYNTH" in path.name
        assert "SYNTH" in text.split("<LineString>")[0]


def test_parcel_too_narrow_for_the_swath_is_refused():
    sliver = Polygon([(5.7, 52.5), (5.70001, 52.5), (5.70001, 52.51), (5.7, 52.51)])  # ~0.7 m wide
    with pytest.raises(sf.SyntheticFlightError):
        sf.plan_job(sliver, plan=PLAN, start=START)


def test_naive_start_is_refused():
    parcel = sf.parcels_from_geojson(json.loads(cli.DEFAULT_PARCELS.read_text(encoding="utf-8")))[0][0]
    with pytest.raises(sf.SyntheticFlightError):
        sf.plan_job(parcel, plan=PLAN, start=datetime(2026, 5, 12, 8, 30))


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _FakeClient:
    """Two pages of a PDOK OGC API response."""

    def __init__(self, pages):
        self.pages = pages
        self.calls: list[tuple[str, dict | None]] = []

    def get(self, url, params=None):
        self.calls.append((url, params))
        return _FakeResponse(self.pages[len(self.calls) - 1])

    def close(self):
        pass


def _square(lon: float, lat: float, size_deg: float) -> dict:
    return {
        "type": "Polygon",
        "coordinates": [[
            [lon, lat], [lon + size_deg, lat], [lon + size_deg, lat + size_deg],
            [lon, lat + size_deg], [lon, lat],
        ]],
    }


def _feature(category: str, size_deg: float, lon: float = 5.72) -> dict:
    return {"type": "Feature", "properties": {"category": category, "gewas": "Test"},
            "geometry": _square(lon, 52.54, size_deg)}


def test_fetch_brp_filters_and_follows_next_link():
    big, small = 0.003, 0.0003  # ~6 ha and ~0.06 ha at this latitude
    client = _FakeClient([
        {
            "features": [
                _feature("Landschapselement", big),
                _feature("Grasland", big),
                _feature("Bouwland", small),
                _feature("Bouwland", big, lon=5.73),
            ],
            "links": [{"rel": "next", "href": "https://api.pdok.nl/next-page"}],
        },
        {"features": [_feature("Bouwland", big, lon=5.74)], "links": []},
    ])

    result = sf.fetch_brp_parcels((5.7, 52.5, 5.8, 52.6), category="Bouwland", limit=5, client=client)

    assert [f["geometry"]["coordinates"][0][0][0] for f in result["features"]] == [5.73, 5.74]
    assert client.calls[0][0] == sf.PDOK_BRP_ITEMS_URL
    assert client.calls[0][1]["bbox"] == "5.700000,52.500000,5.800000,52.600000"
    assert client.calls[1] == ("https://api.pdok.nl/next-page", None)
    assert "PDOK" in result["bron"]
