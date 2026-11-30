"""Observations (PROJECT_SPEC.md §3a; ARCHITECTURE.md §7;
docs/adr/0009-observations.md).

Through the API an observation is always the operator's own: created
accepted and signed by the user who entered it. Proposals come only from
analysis code (app.observations.service.new_proposal) and are reviewed
here. No DELETE: a mistaken observation is rejected or amended. Every
change is an audit event.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from geoalchemy2.shape import to_shape
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application_records.models import ApplicationRecord
from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.flights.normalization.models import Flight
from app.geospatial.crs import reproject, select_calculation_crs
from app.jobs.models import Job
from app.observations import service
from app.observations.models import Observation, ObservationStatus
from app.observations.schemas import (
    ObservationCreateRequest,
    ObservationEditRequest,
    ObservationResponse,
    ObservationReviewRequest,
)
from app.properties import service as boundary_service
from app.properties.models import Property
from app.shared.db import get_db_session

router = APIRouter(tags=["observations"])

# An observation is on or near its parcel; further away is almost always a
# misplaced click or a wrong property, so it is refused with the distance.
MAX_DISTANCE_FROM_PARCEL_M = 1000.0

# A device clock may run a little ahead; an observation from the future is a
# clock or input error, not a finding.
_CLOCK_TOLERANCE = timedelta(minutes=10)
_UNPROCESSABLE = status.HTTP_422_UNPROCESSABLE_CONTENT


def to_response(observation: Observation) -> ObservationResponse:
    return ObservationResponse(
        id=observation.id,
        property_id=observation.property_id,
        job_id=observation.job_id,
        geometry=mapping(to_shape(observation.geometry)),
        observed_at=observation.observed_at,
        category=observation.category,
        description=observation.description,
        severity=observation.severity,
        origin=observation.origin,
        status=observation.status,
        signed_by_user_id=observation.signed_by_user_id,
        signed_at=observation.signed_at,
        review_note=observation.review_note,
        follow_up_flight_id=observation.follow_up_flight_id,
        follow_up_application_record_id=observation.follow_up_application_record_id,
        created_at=observation.created_at,
        updated_at=observation.updated_at,
    )


def _geometry_wkt(geometry: dict) -> str:
    try:
        return service.parse_observation_geometry(geometry).wkt
    except service.InvalidObservationGeometryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


async def _get_or_404(session: AsyncSession, observation_id: uuid.UUID) -> Observation:
    observation = await session.get(Observation, observation_id)
    if observation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Observation not found")
    return observation


async def _validate_links(
    session: AsyncSession, *, property_id: uuid.UUID, job_id: uuid.UUID | None
) -> None:
    if await session.get(Property, property_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Property not found")
    if job_id is not None:
        job = await session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
        if job.property_id is not None and job.property_id != property_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The job belongs to another property",
            )


async def _check_near_parcel(session: AsyncSession, *, property_id: uuid.UUID, geometry: dict) -> None:
    boundary = await boundary_service.get_current_boundary(session, property_id=property_id)
    if boundary is None:
        return  # nothing to compare with; the property page asks for a boundary
    parcel = to_shape(boundary.geometry)
    spot = service.parse_observation_geometry(geometry)
    epsg = select_calculation_crs(parcel)
    distance = reproject(parcel, epsg).distance(reproject(spot, epsg))
    if distance > MAX_DISTANCE_FROM_PARCEL_M:
        raise HTTPException(
            status_code=_UNPROCESSABLE,
            detail=f"The spot is {distance / 1000:.1f} km from the parcel; check where you placed it",
        )


async def _changes(session: AsyncSession, edit: ObservationEditRequest) -> dict:
    changes = edit.model_dump(exclude_unset=True)
    if "geometry" in changes:
        if changes["geometry"] is None:
            raise HTTPException(status_code=_UNPROCESSABLE, detail="geometry is required")
        changes["geometry"] = f"SRID=4326;{_geometry_wkt(changes['geometry'])}"
    for field in ("category", "description"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=_UNPROCESSABLE, detail=f"{field} is required")
    if "description" in changes:
        changes["description"] = changes["description"].strip()
    flight_id = changes.get("follow_up_flight_id")
    if flight_id is not None and await session.get(Flight, flight_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Flight not found")
    record_id = changes.get("follow_up_application_record_id")
    if record_id is not None and await session.get(ApplicationRecord, record_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application record not found")
    return changes


def _same_content(existing: Observation, payload: ObservationCreateRequest) -> bool:
    existing_geometry = to_shape(existing.geometry)
    return (
        existing.property_id == payload.property_id
        and existing.job_id == payload.job_id
        and existing.category == payload.category
        and existing.description == payload.description
        and existing.severity == payload.severity
        and existing.observed_at == payload.observed_at
        and existing_geometry.equals_exact(service.parse_observation_geometry(payload.geometry), 1e-9)
    )


@router.post("/observations", response_model=ObservationResponse, status_code=status.HTTP_201_CREATED)
async def create_observation(
    payload: ObservationCreateRequest,
    response: Response,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ObservationResponse:
    """Record what the operator saw. Safe to resend: the same id with the
    same content returns the stored observation (200); the same id with
    different content is a conflict (409), never a silent overwrite."""
    geometry_wkt = _geometry_wkt(payload.geometry)
    if payload.observed_at > datetime.now(UTC) + _CLOCK_TOLERANCE:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="observed_at is in the future")

    observation_id = payload.id or uuid.uuid4()
    existing = await session.get(Observation, observation_id)
    if existing is not None:
        if _same_content(existing, payload):
            response.status_code = status.HTTP_200_OK
            return to_response(existing)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An observation with this id already exists with different content",
        )

    await _validate_links(session, property_id=payload.property_id, job_id=payload.job_id)
    await _check_near_parcel(session, property_id=payload.property_id, geometry=payload.geometry)
    observation = service.new_manual_observation(
        observation_id=observation_id,
        organization_id=context.organization_id,
        property_id=payload.property_id,
        job_id=payload.job_id,
        geometry_wkt=geometry_wkt,
        observed_at=payload.observed_at,
        category=payload.category,
        description=payload.description,
        severity=payload.severity,
        user_id=context.user_id,
    )
    session.add(observation)
    await session.flush()
    await session.refresh(observation)
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="observation.recorded",
        entity_type="observation",
        entity_id=observation.id,
        detail={"property_id": str(observation.property_id), "category": observation.category.value},
    )
    return to_response(observation)


@router.get("/properties/{property_id}/observations", response_model=list[ObservationResponse])
async def list_property_observations(
    property_id: uuid.UUID,
    observed_from: datetime | None = Query(default=None),
    observed_to: datetime | None = Query(default=None),
    include_rejected: bool = Query(default=False),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[ObservationResponse]:
    """Everything seen on this property, across seasons (PROJECT_SPEC.md §3a)."""
    if await session.get(Property, property_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Property not found")
    query = select(Observation).where(Observation.property_id == property_id)
    if observed_from is not None:
        query = query.where(Observation.observed_at >= observed_from)
    if observed_to is not None:
        query = query.where(Observation.observed_at < observed_to)
    if not include_rejected:
        query = query.where(Observation.status != ObservationStatus.REJECTED)
    rows = (await session.execute(query.order_by(Observation.observed_at.desc()))).scalars().all()
    return [to_response(o) for o in rows]


@router.get("/jobs/{job_id}/observations", response_model=list[ObservationResponse])
async def list_job_observations(
    job_id: uuid.UUID,
    include_rejected: bool = Query(default=False),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[ObservationResponse]:
    if await session.get(Job, job_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    query = select(Observation).where(Observation.job_id == job_id)
    if not include_rejected:
        query = query.where(Observation.status != ObservationStatus.REJECTED)
    rows = (await session.execute(query.order_by(Observation.observed_at.desc()))).scalars().all()
    return [to_response(o) for o in rows]


@router.get("/observations/{observation_id}", response_model=ObservationResponse)
async def get_observation(
    observation_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ObservationResponse:
    return to_response(await _get_or_404(session, observation_id))


@router.patch("/observations/{observation_id}", response_model=ObservationResponse)
async def edit_observation(
    observation_id: uuid.UUID,
    payload: ObservationEditRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ObservationResponse:
    observation = await _get_or_404(session, observation_id)
    changes = await _changes(session, payload)
    if payload.geometry is not None:
        await _check_near_parcel(session, property_id=observation.property_id, geometry=payload.geometry)
    if not changes:
        return to_response(observation)
    try:
        service.edit_signed(observation, user_id=context.user_id, changes=changes)
    except service.ObservationStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await session.flush()
    await session.refresh(observation)
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="observation.edited",
        entity_type="observation",
        entity_id=observation.id,
        detail={"fields": sorted(changes)},
    )
    return to_response(observation)


@router.post("/observations/{observation_id}/review", response_model=ObservationResponse)
async def review_observation(
    observation_id: uuid.UUID,
    payload: ObservationReviewRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ObservationResponse:
    """Accept, amend or reject a system proposal. The reviewer becomes its
    signer (ARCHITECTURE.md §2.8)."""
    observation = await _get_or_404(session, observation_id)
    changes = await _changes(session, payload.changes) if payload.changes else {}
    try:
        service.review(
            observation,
            decision=payload.decision,
            user_id=context.user_id,
            note=payload.note,
            changes=changes,
        )
    except service.ObservationStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await session.flush()
    await session.refresh(observation)
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type=f"observation.{payload.decision.value}",
        entity_type="observation",
        entity_id=observation.id,
        detail={"fields": sorted(changes)} if changes else None,
    )
    return to_response(observation)
