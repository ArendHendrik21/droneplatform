"""Build the frozen content of a customer report (PROJECT_SPEC.md §15;
docs/adr/0007-customer-report.md).

Every figure comes from the same code the internal job page uses:
parcel coverage from app.jobs.parcel_coverage, the treatment records from
the Article 4 customer copy (app.application_records.service), flight
figures from the stored Flight rows. Nothing is recalculated with logic of
its own (ARCHITECTURE.md §23), so the report can leave things out but can
never contradict the internal view.

A value that is not available is stored as None and shown as "niet
beschikbaar", never as 0 (ARCHITECTURE.md §2.4). Texts the customer reads
are Dutch and written into the snapshot at generation time, so a frozen
report keeps saying exactly what it said when it was made.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from geoalchemy2.shape import to_shape
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application_records import service as record_service
from app.application_records.models import ApplicationRecord
from app.customers.models import Customer
from app.flights.normalization.models import Flight, FlightType
from app.jobs.aircraft import flight_input, summarize_job_aircraft
from app.jobs.models import Job
from app.jobs.parcel_coverage import JobParcelCoverageStatus, compute_job_parcel_coverage
from app.observations.models import SIGNED_FINDINGS, Observation
from app.observations.photos import ObservationPhoto
from app.organizations.models import Organization
from app.properties.models import Property
from app.reports.models import ReportSection

# 2: adds the observations section (docs/adr/0009-observations.md).
# 3: observation items list their photos by checksum (docs/adr/0016).
# 4: flights list the aircraft that flew the job, with figures per aircraft,
#    and a flight's aircraft cell carries the operator's name for the drone
#    (docs/adr/0018-multi-aircraft-jobs.md).
SNAPSHOT_SCHEMA_VERSION = 4

SECTION_TITLES: dict[str, str] = {
    ReportSection.OBSERVATIONS.value: "Waarnemingen",
    ReportSection.FLIGHTS.value: "Vluchten",
    ReportSection.FIELD.value: "Perceel",
    ReportSection.COVERAGE.value: "Dekking",
    ReportSection.APPLICATION.value: "Registratie gewasbescherming",
    ReportSection.DATA_QUALITY.value: "Datakwaliteit en beperkingen",
}

DISCLAIMER = (
    "Dit rapport geeft vastgelegde en uit vluchtgegevens berekende waarden weer. "
    "Het is geen verklaring dat de behandeling aan wet- en regelgeving voldoet."
)

COVERAGE_METHOD = (
    "Dekking is berekend uit de vliegroute en de werkbreedte uit het bronbestand van de drone, "
    "niet gemeten op het perceel."
)

_COVERAGE_STATUS_TEXT: dict[JobParcelCoverageStatus, str] = {
    JobParcelCoverageStatus.NO_PROPERTY: "Er is geen perceel aan deze opdracht gekoppeld; "
    "de dekking is niet berekend.",
    JobParcelCoverageStatus.NO_BOUNDARY: "Het perceel heeft geen vastgelegde grens; "
    "de dekking is niet berekend.",
    JobParcelCoverageStatus.NO_APPLICATION_FLIGHTS: "Er zijn geen toepassingsvluchten; "
    "de dekking is niet berekend.",
}

_COVERAGE_WARNING_TEXT: dict[str, str] = {
    "outside_spraying_partly_invisible": "Bij minstens één vlucht was de dekking in het bronbestand al "
    "tot de eigen veldgrens van de drone beperkt. Spuiten buiten het perceel is daardoor mogelijk niet "
    "volledig zichtbaar.",
    "no_flight_coverage": "Geen enkele toepassingsvlucht heeft een berekende dekking.",
}

_FLIGHT_WARNING_TEXT: dict[str, str] = {
    "route_missing": "De vliegroute ontbreekt in het bronbestand.",
    "field_boundary_missing": "Het bronbestand bevat geen veldgrens van de drone.",
    "timestamps_missing": "Tijdstippen ontbreken in het bronbestand.",
    "flight_time_missing": "Het tijdstip van de vlucht ontbreekt in het bronbestand.",
    "start_time_without_timezone": "De starttijd in het bronbestand heeft geen tijdzone.",
    "start_time_from_filename_timezone_unverified": "Het tijdstip komt uit de bestandsnaam; "
    "de tijdzone daarvan is niet bevestigd.",
    "flight_time_crosses_midnight_ambiguous": "De vluchttijd loopt over middernacht; "
    "de datum is niet eenduidig.",
    "application_product_unavailable": "Het middel staat niet in het bronbestand.",
    "application_data_unavailable": "Toepassingsgegevens ontbreken in het bronbestand.",
    "unparseable_flight_duration": "De vluchtduur in het bronbestand kon niet worden gelezen.",
    "unparseable_filename_timestamp": "Het tijdstip in de bestandsnaam kon niet worden gelezen.",
    "unparseable_flight_time": "De vluchttijd in het bronbestand kon niet worden gelezen.",
}

FLIGHT_TYPE_LABELS: dict[str, str] = {
    FlightType.APPLICATION.value: "Toepassing",
    FlightType.RECONNAISSANCE.value: "Verkenning",
}

ORIGIN_LABELS: dict[str, str] = {
    "flight_data": "Uit vluchtgegevens",
    "calculated_from_flight_data": "Berekend uit vluchtgegevens",
    "inferred": "Afgeleid",
    "entered_by_operator": "Ingevoerd door uitvoerder",
    "external_reference": "Externe bron",
}

RECORD_FIELD_LABELS: dict[str, str] = {
    "type_of_use": "Soort gebruik",
    "product_name": "Middel",
    "authorisation_number": "Toelatingsnummer",
    "application_date": "Datum",
    "started_at": "Starttijd",
    "dose_value": "Dosering",
    "dose_unit": "Eenheid dosering",
    "parcel_reference": "Perceelreferentie",
    "area_treated_ha": "Behandelde oppervlakte (ha)",
    "area_treated_m2": "Behandelde oppervlakte",
    "crop_name": "Gewas",
    "crop_eppo_code": "EPPO-code gewas",
    "growth_stage_bbch": "Groeistadium (BBCH)",
    "equipment": "Apparatuur",
    "quantity_applied_value": "Toegepaste hoeveelheid",
    "quantity_applied_unit": "Eenheid hoeveelheid",
}

OBSERVATION_CATEGORY_LABELS: dict[str, str] = {
    "crop_condition": "Gewasstand",
    "damage": "Schade",
    "weeds": "Onkruid",
    "water": "Water",
    "obstacle": "Obstakel",
    "other": "Overig",
}

OBSERVATION_SEVERITY_LABELS: dict[str, str] = {"low": "Laag", "medium": "Middel", "high": "Hoog"}

BOUNDARY_SOURCE_LABELS: dict[str, str] = {
    "drawn": "Ingetekend door uitvoerder",
    "imported": "Geïmporteerd",
    "derived_from_flight": "Overgenomen uit vluchtgegevens",
}


# Flight warnings about the drone's own field boundary and the per-flight
# coverage percentage derived from it. The report does not show either: its
# coverage is measured against the registered parcel. Left out of the
# customer's list (omitting is allowed, PROJECT_SPEC.md §15); the job page
# still shows them.
NOT_IN_CUSTOMER_REPORT: frozenset[str] = frozenset(
    {"coverage_percentage_unavailable", "field_area_unavailable", "field_boundary_missing"}
)


def warning_code(raw: str) -> str:
    """Normalize a stored warning ("code: detail" or "code") to its code."""
    return raw.split(":", 1)[0].strip()


def flight_warning_text(code: str) -> str:
    """Dutch text for a flight quality warning code; unknown codes are shown
    as they are rather than dropped (a limitation is never silently lost)."""
    if code in _FLIGHT_WARNING_TEXT:
        return _FLIGHT_WARNING_TEXT[code]
    if code.startswith("duration_unavailable"):
        return "De vluchtduur is niet beschikbaar: start- of eindtijd ontbreekt."
    if code.startswith("unparseable_"):
        return f"Een waarde in het bronbestand kon niet worden gelezen ({code})."
    if code.startswith("excel_row_"):
        return f"Melding uit het takenrapport ({code})."
    return f"Overige melding in de vluchtgegevens ({code})."


@dataclass(frozen=True, slots=True)
class ReportRequest:
    report_id: uuid.UUID
    version: int
    excluded_sections: list[dict]
    operator_note: str | None


def _float(value: object) -> float | None:
    if value is None:
        return None
    return float(value)  # Numeric columns come back as Decimal


def _local(moment: datetime | None, zone: ZoneInfo) -> datetime | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(zone)


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _json_value(value: object) -> object:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


def _excluded(excluded_sections: Iterable[dict]) -> set[str]:
    return {entry["section"] for entry in excluded_sections}


async def _flights_section(session: AsyncSession, job: Job, zone: ZoneInfo) -> tuple[dict, list[Flight]]:
    flights = list(
        (
            await session.execute(
                select(Flight)
                .where(Flight.job_id == job.id)
                .order_by(Flight.started_at.asc().nullslast(), Flight.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    inputs = [flight_input(flight) for flight in flights]
    items = []
    for flight, facts in zip(flights, inputs, strict=True):
        start = _local(flight.started_at, zone)
        end = _local(flight.ended_at, zone)
        make = " ".join(p for p in (flight.aircraft_manufacturer, flight.aircraft_model) if p) or None
        # The operator's name for the drone first, as on the job page.
        aircraft = f"{facts.nickname} ({make})" if facts.nickname and make else facts.nickname or make
        local_date = start.date().isoformat() if start else None
        local_start = start.strftime("%H:%M") if start else None
        time_source = "flight_data" if start else None
        # DJI task files carry the time only in the file name, in the
        # controller's time zone, which the file does not state. Shown, but
        # marked - the same way the job page shows it.
        filename_stamp = (flight.task_metadata or {}).get("filename_timestamp")
        if start is None and isinstance(filename_stamp, str) and len(filename_stamp) >= 16:
            local_date, local_start = filename_stamp[:10], filename_stamp[11:16]
            time_source = "file_name_unverified"
        items.append(
            {
                "flight_id": str(flight.id),
                "flight_type": flight.flight_type.value,
                "flight_type_label": FLIGHT_TYPE_LABELS.get(
                    flight.flight_type.value, flight.flight_type.value
                ),
                "started_at": _iso(flight.started_at),
                "ended_at": _iso(flight.ended_at),
                "local_date": local_date,
                "local_start": local_start,
                "local_end": end.strftime("%H:%M") if end else None,
                "time_source": time_source,
                "aircraft": aircraft,
                "source_format": flight.source_format.value,
                "duration_seconds": _float(flight.duration_seconds),
                "covered_area_m2": _float(flight.covered_area_m2),
                "application_volume_liters": _float(flight.application_volume_liters),
            }
        )

    durations = [i["duration_seconds"] for i in items if i["duration_seconds"] is not None]
    volumes = [
        i["application_volume_liters"]
        for i in items
        if i["flight_type"] == FlightType.APPLICATION.value and i["application_volume_liters"] is not None
    ]
    application_count = sum(1 for i in items if i["flight_type"] == FlightType.APPLICATION.value)
    verified = sorted({i["local_date"] for i in items if i["time_source"] == "flight_data"})
    from_file_name = sorted({i["local_date"] for i in items if i["time_source"] == "file_name_unverified"})
    dates = verified or from_file_name
    totals = {
        "flight_count": len(items),
        "application_flight_count": application_count,
        # A sum over the flights that report the value, with how many did -
        # never a total that silently treats a missing value as zero.
        "total_duration_seconds": sum(durations) if durations else None,
        "duration_known_count": len(durations),
        "total_application_volume_liters": sum(volumes) if volumes else None,
        "volume_known_count": len(volumes),
        "first_local_date": dates[0] if dates else None,
        "last_local_date": dates[-1] if dates else None,
        "dates_from_file_name": bool(dates) and not verified,
    }
    # Per aircraft, from the same grouping as the job page. Pilot names stay
    # out: they are internal (FLIGHT_DATA_SPEC.md §7). So does the summed
    # area per aircraft - it counts overlap twice; the coverage section has
    # the job's area on the parcel.
    summary = summarize_job_aircraft(inputs)
    aircraft_rows = [
        {
            "label": group.nicknames[0] if group.nicknames else None,
            "make_model": " ".join(p for p in (group.manufacturer, group.model) if p) or None,
            "identifier": group.identifier,
            "flight_count": len(group.flight_ids),
            "application_flight_count": group.application_flight_count,
            "duration_seconds": group.duration_seconds,
            "duration_known_count": len(group.flight_ids) - group.duration_unknown_flight_count,
            "application_volume_liters": group.application_volume_liters,
            "volume_known_count": group.application_flight_count - group.volume_unknown_flight_count,
        }
        for group in summary.aircraft
    ]
    return {
        "included": True,
        "items": items,
        "totals": totals,
        "aircraft": aircraft_rows,
        "unidentified_aircraft_flight_count": len(summary.unidentified_flight_ids),
    }, flights


def _feature(layer: str, geometry, **properties: object) -> dict:
    return {"type": "Feature", "properties": {"layer": layer, **properties}, "geometry": mapping(geometry)}


async def build_snapshot(
    session: AsyncSession,
    *,
    job: Job,
    organization: Organization,
    request: ReportRequest,
    generated_at: datetime,
) -> dict:
    zone = ZoneInfo(organization.time_zone)
    excluded = _excluded(request.excluded_sections)

    customer = await session.get(Customer, job.customer_id) if job.customer_id else None
    prop = await session.get(Property, job.property_id) if job.property_id else None

    flights_section, flights = await _flights_section(session, job, zone)
    sections: dict[str, dict] = {}
    quality: list[dict] = []

    # --- flights ---
    sections[ReportSection.FLIGHTS.value] = (
        flights_section if ReportSection.FLIGHTS.value not in excluded else {"included": False}
    )
    if not flights:
        quality.append({"code": "no_flights", "text": "Er zijn geen vluchten aan deze opdracht gekoppeld."})
    # One line per kind of warning, saying how many flights it concerns -
    # not one line per flight per warning.
    by_code: dict[str, list[dict]] = {}
    for item, flight in zip(flights_section["items"], flights, strict=True):
        for raw in flight.quality_warnings or []:
            code = warning_code(raw)
            if code in NOT_IN_CUSTOMER_REPORT:
                continue
            if item not in by_code.setdefault(code, []):
                by_code[code].append(item)
    for code, affected in by_code.items():
        if len(affected) == 1:
            only = affected[0]
            when = "onbekend tijdstip"
            if only["local_date"] and only["local_start"]:
                year, month, day = only["local_date"].split("-")
                when = f"{day}-{month}-{year} {only['local_start']}"
            prefix = f"Vlucht {when}"
        elif len(affected) == len(flights):
            prefix = "Alle vluchten" if len(flights) > 2 else "Beide vluchten"
        else:
            prefix = f"{len(affected)} van {len(flights)} vluchten"
        quality.append(
            {
                "code": code,
                "flight_ids": [i["flight_id"] for i in affected],
                "text": f"{prefix}: {flight_warning_text(code)}",
            }
        )

    # --- field and coverage: one calculation, shared ---
    coverage = await compute_job_parcel_coverage(session, job)
    boundary = coverage.boundary
    boundary_feature = (
        _feature("parcel_boundary", to_shape(boundary.geometry), boundary_version=boundary.version)
        if boundary is not None
        else None
    )

    if ReportSection.FIELD.value in excluded:
        sections[ReportSection.FIELD.value] = {"included": False}
    else:
        field: dict = {
            "included": True,
            "property_name": prop.name if prop else None,
            "parcel_reference": prop.parcel_reference if prop else None,
            "boundary": None,
        }
        if boundary is not None:
            field["boundary"] = {
                "version": boundary.version,
                "source_type": boundary.source_type.value,
                "source_label": BOUNDARY_SOURCE_LABELS.get(
                    boundary.source_type.value, boundary.source_type.value
                ),
                "source_reference": boundary.source_reference,
                "area_m2": _float(boundary.area_m2),
                "recorded_at": _iso(boundary.created_at),
                "feature": boundary_feature,
            }
        sections[ReportSection.FIELD.value] = field

    coverage_text = _COVERAGE_STATUS_TEXT.get(coverage.status)
    if coverage_text:
        quality.append({"code": f"coverage_{coverage.status.value}", "text": coverage_text})
    result = coverage.result
    if result is not None:
        for code in result.warnings:
            if code == "flights_without_coverage":
                n = len(result.flights_without_coverage)
                text = (
                    f"{n} toepassingsvlucht{'en' if n != 1 else ''} zonder berekende dekking; "
                    "deze tellen niet mee in de dekking."
                )
            else:
                text = _COVERAGE_WARNING_TEXT.get(code, f"Melding bij de dekking: {code}.")
            quality.append({"code": code, "text": text})

    if ReportSection.COVERAGE.value in excluded:
        sections[ReportSection.COVERAGE.value] = {"included": False}
    else:
        cov: dict = {
            "included": True,
            "status": coverage.status.value,
            "status_text": coverage_text,
            "method": COVERAGE_METHOD,
            "application_flight_count": coverage.application_flight_count,
            "boundary_version": boundary.version if boundary is not None else None,
        }
        features = []
        if result is not None:
            cov.update(
                {
                    "parcel_area_m2": result.parcel_area_m2,
                    "covered_m2": result.covered_m2,
                    "coverage_percentage": result.coverage_percentage,
                    "uncovered_m2": result.uncovered_m2,
                    "sprayed_outside_m2": result.sprayed_outside_m2,
                    "overlap_m2": result.overlap_m2,
                    "calculation_crs": result.calculation_crs,
                    "algorithm_version": result.algorithm_version,
                    "flights_without_coverage": len(result.flights_without_coverage),
                }
            )
            for layer, geometry in (
                ("parcel_covered", result.covered_geometry),
                ("parcel_uncovered", result.uncovered_geometry),
                ("sprayed_outside", result.outside_geometry),
            ):
                if geometry is not None:
                    features.append(_feature(layer, geometry))
        if boundary_feature is not None:
            features.append(boundary_feature)
        cov["map"] = {"type": "FeatureCollection", "features": features}
        sections[ReportSection.COVERAGE.value] = cov

    # --- application records: the Article 4 customer copy ---
    if ReportSection.APPLICATION.value in excluded:
        sections[ReportSection.APPLICATION.value] = {"included": False}
    else:
        records = list(
            (
                await session.execute(
                    select(ApplicationRecord)
                    .where(ApplicationRecord.job_id == job.id, ApplicationRecord.voided_at.is_(None))
                    .order_by(
                        ApplicationRecord.application_date.asc().nullslast(),
                        ApplicationRecord.created_at.asc(),
                    )
                )
            )
            .scalars()
            .all()
        )
        provenance = await record_service.latest_provenance(session, [r.id for r in records])
        copy = record_service.build_export_json(
            record_service.ExportContext(
                job_reference=job.reference,
                customer_name=customer.name if customer else None,
                property_name=prop.name if prop else None,
                generated_at=generated_at,
            ),
            records,
            provenance,
        )
        entries = []
        for entry in copy["records"]:
            rows = []
            for name, cell in entry["fields"].items():
                origin = cell["origin"]
                rows.append(
                    {
                        "field": name,
                        "label": RECORD_FIELD_LABELS.get(name, name),
                        "value": _json_value(cell["value"]),
                        "origin": origin,
                        "origin_label": ORIGIN_LABELS.get(origin, origin) if origin else None,
                    }
                )
            entries.append(
                {
                    "record_id": entry["record_id"],
                    "rows": rows,
                    "start_time_local": entry["start_time_local"],
                    "time_zone": entry["time_zone"],
                    "missing_fields": entry["missing_fields"],
                    "missing_labels": [RECORD_FIELD_LABELS.get(f, f) for f in entry["missing_fields"]],
                }
            )
            if entry["missing_fields"]:
                quality.append(
                    {
                        "code": "application_record_incomplete",
                        "record_id": entry["record_id"],
                        "text": "Registratie gewasbescherming niet volledig ingevuld: "
                        + ", ".join(RECORD_FIELD_LABELS.get(f, f) for f in entry["missing_fields"])
                        + ".",
                    }
                )
        sections[ReportSection.APPLICATION.value] = {
            "included": True,
            "document": copy["document"],
            "note": "Afschrift van de registratie (artikel 4 van Uitvoeringsverordening (EU) 2023/564). "
            "Herkomst per waarde: uit vluchtgegevens, berekend, of ingevoerd door de uitvoerder.",
            "records": entries,
        }

    # --- observations: only signed findings, never proposals or rejected
    # ones (ARCHITECTURE.md §2.8; TESTING.md §9a) ---
    if ReportSection.OBSERVATIONS.value in excluded:
        sections[ReportSection.OBSERVATIONS.value] = {"included": False}
    else:
        observations = list(
            (
                await session.execute(
                    select(Observation)
                    .where(Observation.job_id == job.id, Observation.status.in_(SIGNED_FINDINGS))
                    .order_by(Observation.observed_at.asc(), Observation.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        photo_rows = (
            (
                await session.execute(
                    select(ObservationPhoto)
                    .where(
                        ObservationPhoto.observation_id.in_([o.id for o in observations]),
                        ObservationPhoto.withdrawn_at.is_(None),
                    )
                    .order_by(ObservationPhoto.created_at.asc())
                )
            )
            .scalars()
            .all()
            if observations
            else []
        )
        photos_by_observation: dict = {}
        for photo in photo_rows:
            photos_by_observation.setdefault(photo.observation_id, []).append(
                {
                    "photo_id": str(photo.id),
                    "sha256": photo.sha256_checksum,
                    "caption": photo.caption,
                    # EXIF time as written in the photo: no zone, not converted.
                    "taken_local": photo.taken_at.strftime("%d-%m-%Y %H:%M") if photo.taken_at else None,
                    "distance_m": round(photo.distance_to_observation_m)
                    if photo.distance_to_observation_m is not None
                    else None,
                }
            )
        items = []
        for number, observation in enumerate(observations, start=1):
            seen = _local(observation.observed_at, zone)
            severity = observation.severity.value if observation.severity else None
            signed = _local(observation.signed_at, zone)
            items.append(
                {
                    "number": number,
                    "observation_id": str(observation.id),
                    "local_date": seen.date().isoformat(),
                    "local_time": seen.strftime("%H:%M"),
                    "category": observation.category.value,
                    "category_label": OBSERVATION_CATEGORY_LABELS[observation.category.value],
                    "severity": severity,
                    "severity_label": OBSERVATION_SEVERITY_LABELS[severity] if severity else None,
                    "description": observation.description,
                    "status": observation.status.value,
                    "signed_at_local": signed.strftime("%d-%m-%Y %H:%M") if signed else None,
                    "feature": _feature(
                        "observation", to_shape(observation.geometry), number=number
                    ),
                    "photos": photos_by_observation.get(observation.id, []),
                }
            )
        sections[ReportSection.OBSERVATIONS.value] = {
            "included": True,
            "note": "Waarnemingen die de uitvoerder heeft vastgesteld en ondertekend. "
            "Voorstellen die niet zijn beoordeeld, staan er niet in.",
            "items": items,
        }

    excluded_entries = [
        {
            "section": e["section"],
            "title": SECTION_TITLES.get(e["section"], e["section"]),
        }
        for e in request.excluded_sections
    ]

    if ReportSection.DATA_QUALITY.value in excluded:
        sections[ReportSection.DATA_QUALITY.value] = {"included": False}
    else:
        sections[ReportSection.DATA_QUALITY.value] = {"included": True, "items": quality}

    first = flights_section["totals"]["first_local_date"]
    last = flights_section["totals"]["last_local_date"]
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "report_id": str(request.report_id),
        "version": request.version,
        "generated_at": generated_at.isoformat(),
        "generated_at_local": _local(generated_at, zone).strftime("%d-%m-%Y %H:%M"),
        "time_zone": organization.time_zone,
        "organization": {"name": organization.name},
        "job": {
            "id": str(job.id),
            "reference": job.reference,
            "customer_name": customer.name if customer else None,
            "property_name": prop.name if prop else None,
            "service_requested": job.service_requested,
            "planned_date": _iso(job.planned_date),
            "first_flight_date": first,
            "last_flight_date": last,
            "flight_dates_from_file_name": flights_section["totals"]["dates_from_file_name"],
        },
        "sections": sections,
        # What the operator left out is stated in the report itself
        # (PROJECT_SPEC.md §15, §23: omitted is recorded, never silent).
        # The operator's reason stays internal, on the report row.
        "excluded_sections": excluded_entries,
        "operator_note": request.operator_note,
        "disclaimer": DISCLAIMER,
    }
