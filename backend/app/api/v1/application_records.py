"""Application records - the treatment record of Implementing Regulation (EU)
2023/564 (PROJECT_SPEC.md §13a; docs/adr/0005-application-record.md).

Staff roles only (require_staff_role), like Customers/Properties/Jobs. There
is no DELETE: a mistaken record is voided (ADR 0005 §4). Every write and
every customer export is an audit event (ARCHITECTURE.md §21).
"""

import json
import uuid
from datetime import UTC, datetime
from enum import StrEnum

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application_records import service
from app.application_records.models import ApplicationRecord
from app.application_records.prefill import (
    PrefillResult,
    add_parcel_reference_from_property,
    propose_from_flights,
)
from app.application_records.schemas import (
    ApplicationRecordCreateRequest,
    ApplicationRecordResponse,
    ApplicationRecordUpdateRequest,
    ApplicationRecordVoidRequest,
)
from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.customers.models import Customer
from app.jobs.models import Job
from app.organizations.models import Organization
from app.organizations.time_zone import DEFAULT_TIME_ZONE
from app.properties.models import Property
from app.shared.db import get_db_session

router = APIRouter(tags=["application-records"])


class ExportFormat(StrEnum):
    JSON = "json"
    CSV = "csv"


async def _get_job_or_404(session: AsyncSession, job_id: uuid.UUID) -> Job:
    job = await session.get(Job, job_id)
    if job is None:
        # Missing and cross-organization look identical on purpose (SECURITY.md §16).
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


async def _get_record_or_404(session: AsyncSession, record_id: uuid.UUID) -> ApplicationRecord:
    record = await session.get(ApplicationRecord, record_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application record not found")
    return record


async def _response(session: AsyncSession, record: ApplicationRecord, notes: list[str] | None = None):
    await session.refresh(record)
    provenance = await service.latest_provenance(session, [record.id])
    return service.to_response(record, provenance[record.id], prefill_notes=notes or [])


@router.get("/jobs/{job_id}/application-records", response_model=list[ApplicationRecordResponse])
async def list_application_records(
    job_id: uuid.UUID,
    include_voided: bool = Query(default=True),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[ApplicationRecordResponse]:
    await _get_job_or_404(session, job_id)
    query = select(ApplicationRecord).where(ApplicationRecord.job_id == job_id)
    if not include_voided:
        query = query.where(ApplicationRecord.voided_at.is_(None))
    records = (
        (await session.execute(query.order_by(ApplicationRecord.created_at.asc()))).scalars().all()
    )
    provenance = await service.latest_provenance(session, [r.id for r in records])
    return [service.to_response(r, provenance[r.id]) for r in records]


@router.post(
    "/jobs/{job_id}/application-records",
    response_model=ApplicationRecordResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_application_record(
    job_id: uuid.UUID,
    payload: ApplicationRecordCreateRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationRecordResponse:
    job = await _get_job_or_404(session, job_id)
    organization = await session.get(Organization, context.organization_id)
    time_zone = organization.time_zone if organization is not None else DEFAULT_TIME_ZONE
    try:
        service.ensure_supported_type(payload.type_of_use)
    except service.UnsupportedTypeOfUseError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    prefill = None
    if payload.prefill_from_flights:
        facts = await service.load_application_flight_facts(session, job_id)
        parcel = await service.load_parcel_area_facts(session, job)
        prefill = propose_from_flights(facts, time_zone=time_zone, parcel=parcel)

    explicit = payload.model_dump(
        exclude_unset=True, exclude={"type_of_use", "prefill_from_flights"}
    )
    # The parcel is the property's, not the flights': inherit it whether or
    # not flight prefill was asked for, unless the operator typed one.
    if "parcel_reference" not in explicit and job.property_id is not None:
        property_ = await session.get(Property, job.property_id)
        if property_ is not None and property_.parcel_reference:
            prefill = prefill or PrefillResult(time_zone=time_zone)
            add_parcel_reference_from_property(
                prefill, property_id=property_.id, parcel_reference=property_.parcel_reference
            )
    record = await service.create_record(
        session,
        organization_id=context.organization_id,
        user_id=context.user_id,
        job_id=job_id,
        type_of_use=payload.type_of_use,
        explicit_values=explicit,
        prefill=prefill,
        time_zone=time_zone,
    )
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="application_record.created",
        entity_type="application_record",
        entity_id=record.id,
        detail={
            "job_id": str(job_id),
            "prefilled_fields": sorted(prefill.values) if prefill else [],
            "entered_fields": sorted(k for k, v in explicit.items() if v is not None),
        },
    )
    return await _response(session, record, prefill.notes if prefill else None)


@router.get("/application-records/{record_id}", response_model=ApplicationRecordResponse)
async def get_application_record(
    record_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationRecordResponse:
    record = await _get_record_or_404(session, record_id)
    return await _response(session, record)


@router.patch("/application-records/{record_id}", response_model=ApplicationRecordResponse)
async def update_application_record(
    record_id: uuid.UUID,
    payload: ApplicationRecordUpdateRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationRecordResponse:
    record = await _get_record_or_404(session, record_id)
    if record.voided_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="A voided application record cannot be changed"
        )
    changed = service.apply_update(
        session,
        organization_id=context.organization_id,
        record=record,
        changes=payload.model_dump(exclude_unset=True),
    )
    if changed:
        await session.flush()
        await record_audit_event(
            session,
            organization_id=context.organization_id,
            actor_user_id=context.user_id,
            event_type="application_record.updated",
            entity_type="application_record",
            entity_id=record.id,
            detail={"fields": sorted(changed)},
        )
    return await _response(session, record)


@router.post("/application-records/{record_id}/void", response_model=ApplicationRecordResponse)
async def void_application_record(
    record_id: uuid.UUID,
    payload: ApplicationRecordVoidRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationRecordResponse:
    record = await _get_record_or_404(session, record_id)
    if record.voided_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Application record is already voided"
        )
    service.void_record(record, user_id=context.user_id, reason=payload.reason.strip())
    await session.flush()
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="application_record.voided",
        entity_type="application_record",
        entity_id=record.id,
        detail={"reason": payload.reason.strip()},
    )
    return await _response(session, record)


@router.get("/jobs/{job_id}/application-records/export")
async def export_application_records(
    job_id: uuid.UUID,
    format: ExportFormat = Query(default=ExportFormat.JSON),  # noqa: A002
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """The customer's copy of the records (Article 4 of 2023/564: access or a
    copy "without undue delay"), machine-readable (Article 2). Voided records
    and the applicator's name are left out (ADR 0005 §5)."""
    job = await _get_job_or_404(session, job_id)
    records = (
        (
            await session.execute(
                select(ApplicationRecord)
                .where(ApplicationRecord.job_id == job_id, ApplicationRecord.voided_at.is_(None))
                .order_by(
                    ApplicationRecord.application_date.asc().nullslast(), ApplicationRecord.created_at.asc()
                )
            )
        )
        .scalars()
        .all()
    )
    provenance = await service.latest_provenance(session, [r.id for r in records])

    customer_name = None
    if job.customer_id is not None:
        customer = await session.get(Customer, job.customer_id)
        customer_name = customer.name if customer else None
    property_name = None
    if job.property_id is not None:
        prop = await session.get(Property, job.property_id)
        property_name = prop.name if prop else None

    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="application_records.exported",
        entity_type="job",
        entity_id=job.id,
        detail={"format": format.value, "record_count": len(records)},
    )

    filename = f"application-records-{job_id}.{format.value}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    if format is ExportFormat.CSV:
        return Response(
            content=service.build_export_csv(records, provenance),
            media_type="text/csv; charset=utf-8",
            headers=headers,
        )

    payload = service.build_export_json(
        service.ExportContext(
            job_reference=job.reference,
            customer_name=customer_name,
            property_name=property_name,
            generated_at=datetime.now(UTC),
        ),
        records,
        provenance,
    )
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers=headers,
    )
