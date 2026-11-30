"""Generate synthetic DJI Agras and XAG flight files over parcel boundaries.

Two steps, each optional:

1. Fetch real parcel boundaries (BRP Gewaspercelen, RVO via PDOK, public
   domain) for a bounding box - needs internet:

    uv run python scripts/generate_synthetic_flights.py brp \\
        --bbox 5.70,52.53,5.78,52.57 --category Bouwland --limit 5 \\
        --out percelen.geojson

2. Turn every parcel in a GeoJSON file into a spraying job, written as DJI
   AGMS flight files (one KML per tank) and/or one XAG field export:

    uv run python scripts/generate_synthetic_flights.py generate \\
        --parcels percelen.geojson --out synthetische-vluchten \\
        --start "2026-05-12 08:30" --dose 20 --spacing 7

   Without --parcels it uses the illustrative parcel in
   fixtures/synthetic/ (a hand-drawn shape near Dronten, not BRP data).

The output folder gets one subfolder per parcel with the KMLs and a
manifest.json holding the ground truth (areas, litres, flight times) to
compare the platform's results against. Load the files into a demo with
scripts/seed_demo_data.py, or upload them in the app.

Every file is marked synthetic (XML comment, "SYNTH" aircraft name and
serial, pilot "Synthetische piloot"). See scripts/synthetic_flights.py.
"""

import argparse
import json
import random
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import synthetic_flights as sf  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_PARCELS = REPO_ROOT / "fixtures" / "synthetic" / "illustratief_perceel_dronten.geojson"


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()[:60] or "perceel"


def generate(
    *,
    parcels_geojson: dict,
    out_dir: Path,
    start: datetime,
    plan: sf.SprayPlan,
    formats: tuple[str, ...] = ("dji", "xag"),
    local_tz: str = "Europe/Amsterdam",
    dji_filename_tz: str = "Asia/Shanghai",
    task_area_unit: str = "acres",
    seed: int = 0,
) -> list[dict]:
    """Write the files; returns one manifest per parcel."""
    rng = random.Random(seed)
    manifests = []
    for number, (polygon, props) in enumerate(sf.parcels_from_geojson(parcels_geojson), start=1):
        label = str(props.get("naam") or props.get("gewas") or f"perceel {number}")
        parcel_dir = out_dir / f"{number:02d}-{_slug(label)}"
        parcel_dir.mkdir(parents=True, exist_ok=True)
        job = sf.plan_job(polygon, plan=plan, start=start, seed=seed + number)
        files = []
        if "dji" in formats:
            for flight in job.flights:
                record_id = f"R{rng.randrange(10**9, 10**10)}"
                name = sf.dji_agms_filename(flight, record_id, filename_tz=dji_filename_tz)
                (parcel_dir / name).write_bytes(
                    sf.dji_agms_kml(flight, plan, record_id=record_id, task_area_unit=task_area_unit)
                )
                files.append(name)
        if "xag" in formats:
            name = f"SYNTH_xag_{_slug(label)}.kml"
            (parcel_dir / name).write_bytes(sf.xag_kml(job, land_name=label, local_tz=local_tz))
            files.append(name)
        data = sf.manifest(job, files, props)
        data["dji_filename_timezone"] = dji_filename_tz
        data["local_timezone"] = local_tz
        (parcel_dir / "manifest.json").write_text(sf.dump_manifest(data), encoding="utf-8")
        manifests.append(data)
    return manifests


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    brp = sub.add_parser("brp", help="Download BRP parcels for a bounding box (needs internet)")
    brp.add_argument("--bbox", required=True, help="minlon,minlat,maxlon,maxlat (WGS84)")
    brp.add_argument("--category", default="Bouwland", help='BRP category, or "alle"')
    brp.add_argument("--min-area-ha", type=float, default=1.0)
    brp.add_argument("--limit", type=int, default=5)
    brp.add_argument("--out", required=True, type=Path)

    gen = sub.add_parser("generate", help="Write synthetic flight files for each parcel")
    gen.add_argument("--parcels", type=Path, default=DEFAULT_PARCELS)
    gen.add_argument("--out", required=True, type=Path)
    gen.add_argument("--start", default="2026-05-12 08:30", help="Local start, YYYY-MM-DD HH:MM")
    gen.add_argument("--timezone", default="Europe/Amsterdam", help="Time zone of --start")
    gen.add_argument(
        "--dji-filename-timezone",
        default="Asia/Shanghai",
        help="Zone of the DJI file-name stamp. Default mirrors the suspected, "
        "unverified behaviour of real exports (UTC+8, docs/BACKLOG.md item 4).",
    )
    gen.add_argument("--formats", default="dji,xag", help="dji, xag or dji,xag")
    gen.add_argument("--task-area-unit", choices=["acres", "ha", "m2"], default="acres")
    gen.add_argument("--spacing", type=float, default=7.0, help="Route spacing / swath (m)")
    gen.add_argument("--speed", type=float, default=6.0, help="m/s")
    gen.add_argument("--height", type=float, default=3.0, help="m")
    gen.add_argument("--dose", type=float, default=20.0, help="L/ha")
    gen.add_argument("--tank", type=float, default=40.0, help="L")
    gen.add_argument("--seed", type=int, default=0)

    args = parser.parse_args(argv)

    if args.command == "brp":
        bbox = tuple(float(v) for v in args.bbox.split(","))
        if len(bbox) != 4:
            parser.error("--bbox needs four numbers")
        data = sf.fetch_brp_parcels(
            bbox,  # type: ignore[arg-type]
            category=None if args.category.lower() == "alle" else args.category,
            min_area_ha=args.min_area_ha,
            limit=args.limit,
        )
        args.out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        print(f"{len(data['features'])} percelen geschreven naar {args.out}")
        return

    start = datetime.strptime(args.start, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(args.timezone))
    plan = sf.SprayPlan(
        route_spacing_m=args.spacing,
        speed_m_s=args.speed,
        height_m=args.height,
        dose_l_per_ha=args.dose,
        tank_l=args.tank,
    )
    manifests = generate(
        parcels_geojson=json.loads(args.parcels.read_text(encoding="utf-8")),
        out_dir=args.out,
        start=start,
        plan=plan,
        formats=tuple(f.strip() for f in args.formats.split(",") if f.strip()),
        local_tz=args.timezone,
        dji_filename_tz=args.dji_filename_timezone,
        task_area_unit=args.task_area_unit,
        seed=args.seed,
    )
    for m in manifests:
        print(
            f"{m['parcel_properties'].get('naam') or m['parcel_properties'].get('gewas') or 'perceel'}: "
            f"{m['parcel_area_m2'] / 10_000:.2f} ha, {len(m['flights'])} vluchten, "
            f"{m['total_spray_l']:.1f} L"
        )


if __name__ == "__main__":
    main()
