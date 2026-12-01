"""Photos on an observation (docs/adr/0016-observation-photos.md)."""

import io
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from geoalchemy2.shape import to_shape
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.documents.service import safe_filename, sha256
from app.observations import photos
from app.observations.models import Observation
from app.observations.photos import ObservationPhoto
from app.shared.db import get_db_session
from app.shared.storage import StorageService

router = APIRouter(tags=["observation-photos"])

_UNPROCESSABLE = 422
# Beyond this the photo's own position and the observation's spot disagree
# enough to show; the spot is never moved (docs/adr/0016).
FAR_FROM_SPOT_M = 100.0


class PhotoResponse(BaseModel):
    id: uuid.UUID
    observation_id: uuid.UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256_checksum: str
    width_px: int | None
    height_px: int | None
    taken_at: datetime | None
    exif_latitude: float | None
    exif_longitude: float | None
    distance_to_observation_m: float | None
    far_from_spot: bool
    caption: str | None
    uploaded_by_user_id: uuid.UUID | None
    created_at: datetime
    withdrawn_at: datetime | None
    withdrawn_reason: str | None


class CaptionUpdate(BaseModel):
    caption: str | None = Field(default=None, max_length=300)


class WithdrawRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


def _response(photo: ObservationPhoto) -> PhotoResponse:
    distance = photo.distance_to_observation_m
    return PhotoResponse(
        id=photo.id,
        observation_id=photo.observation_id,
        original_filename=photo.original_filename,
        mime_type=photo.mime_type,
        size_bytes=photo.size_bytes,
        sha256_checksum=photo.sha256_checksum,
        width_px=photo.width_px,
        height_px=photo.height_px,
        taken_at=photo.taken_at,
        exif_latitude=photo.exif_latitude,
        exif_longitude=photo.exif_longitude,
        distance_to_observation_m=round(distance, 1) if distance is not None else None,
        far_from_spot=distance is not None and distance > FAR_FROM_SPOT_M,
        caption=photo.caption,
        uploaded_by_user_id=photo.uploaded_by_user_id,
        created_at=photo.created_at,
        withdrawn_at=photo.withdrawn_at,
        withdrawn_reason=photo.withdrawn_reason,
    )


async def _observation_or_404(session: AsyncSession, observation_id: uuid.UUID) -> Observation:
    observation = (
        await session.execute(select(Observation).where(Observation.id == observation_id))
    ).scalar_one_or_none()
    if observation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Observation not found")
    return observation


async def _photo_or_404(
    session: AsyncSession, photo_id: uuid.UUID, *, lock: bool = False
) -> ObservationPhoto:
    query = select(ObservationPhoto).where(ObservationPhoto.id == photo_id)
    if lock:
        query = query.with_for_update()
    photo = (await session.execute(query)).scalar_one_or_none()
    if photo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")
    return photo


async def _audit(
    session: AsyncSession, context: RequestContext, event: str, photo: ObservationPhoto, **detail
):
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type=event,
        entity_type="observation",
        entity_id=photo.observation_id,
        detail={"photo_id": str(photo.id), **detail},
    )


@router.post(
    "/observations/{observation_id}/photos", response_model=PhotoResponse, status_code=status.HTTP_201_CREATED
)
async def upload_photo(
    observation_id: uuid.UUID,
    file: UploadFile = File(...),
    caption: str | None = Form(default=None, max_length=300),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PhotoResponse:
    observation = await _observation_or_404(session, observation_id)
    content = await file.read()
    try:
        facts = photos.read(content)
    except photos.PhotoUploadError as exc:
        raise HTTPException(status_code=_UNPROCESSABLE, detail=str(exc)) from exc
    distance = None
    if facts.latitude is not None and facts.longitude is not None:
        spot = to_shape(observation.geometry)
        point = spot if spot.geom_type == "Point" else spot.representative_point()
        distance = photos.distance_m(facts.latitude, facts.longitude, point.y, point.x)
    filename = safe_filename(file.filename or "photo")
    storage = StorageService()
    key = storage.generate_storage_key(
        organization_id=context.organization_id, category="observation-photos", filename=filename
    )
    storage.upload(key=key, fileobj=io.BytesIO(content), content_type=facts.mime_type)
    photo = ObservationPhoto(
        organization_id=context.organization_id,
        observation_id=observation.id,
        original_filename=filename,
        mime_type=facts.mime_type,
        size_bytes=len(content),
        sha256_checksum=sha256(content),
        storage_key=key,
        width_px=facts.width_px,
        height_px=facts.height_px,
        taken_at=facts.taken_at,
        exif_latitude=facts.latitude,
        exif_longitude=facts.longitude,
        distance_to_observation_m=distance,
        caption=caption.strip() if caption and caption.strip() else None,
        uploaded_by_user_id=context.user_id,
    )
    session.add(photo)
    await session.flush()
    await session.refresh(photo)
    await _audit(session, context, "observation.photo_added", photo, sha256=photo.sha256_checksum)
    return _response(photo)


@router.get("/observations/{observation_id}/photos", response_model=list[PhotoResponse])
async def list_photos(
    observation_id: uuid.UUID,
    include_withdrawn: bool = False,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[PhotoResponse]:
    await _observation_or_404(session, observation_id)
    query = select(ObservationPhoto).where(ObservationPhoto.observation_id == observation_id)
    if not include_withdrawn:
        query = query.where(ObservationPhoto.withdrawn_at.is_(None))
    rows = (await session.execute(query.order_by(ObservationPhoto.created_at))).scalars().all()
    return [_response(p) for p in rows]


@router.get("/jobs/{job_id}/observation-photos", response_model=list[PhotoResponse])
async def job_photos(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[PhotoResponse]:
    """Current photos of all observations on a job, for the job page."""
    rows = (
        (
            await session.execute(
                select(ObservationPhoto)
                .join(Observation, Observation.id == ObservationPhoto.observation_id)
                .where(Observation.job_id == job_id, ObservationPhoto.withdrawn_at.is_(None))
                .order_by(ObservationPhoto.created_at)
            )
        )
        .scalars()
        .all()
    )
    return [_response(p) for p in rows]


@router.get("/observation-photos/{photo_id}/file")
async def photo_file(
    photo_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    photo = await _photo_or_404(session, photo_id)
    content = StorageService().download(key=photo.storage_key)
    if sha256(content) != photo.sha256_checksum:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The stored photo does not match its checksum",
        )
    return Response(
        content=content,
        media_type=photo.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{photo.original_filename}"',
            "X-Content-SHA256": photo.sha256_checksum,
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.patch("/observation-photos/{photo_id}", response_model=PhotoResponse)
async def update_caption(
    photo_id: uuid.UUID,
    payload: CaptionUpdate,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PhotoResponse:
    photo = await _photo_or_404(session, photo_id, lock=True)
    if photo.withdrawn_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The photo was withdrawn")
    before = photo.caption
    photo.caption = payload.caption.strip() if payload.caption and payload.caption.strip() else None
    await session.flush()
    await session.refresh(photo)
    if before != photo.caption:
        await _audit(
            session,
            context,
            "observation.photo_caption_changed",
            photo,
            previous=before,
            caption=photo.caption,
        )
    return _response(photo)


@router.post("/observation-photos/{photo_id}/withdraw", response_model=PhotoResponse)
async def withdraw_photo(
    photo_id: uuid.UUID,
    payload: WithdrawRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PhotoResponse:
    photo = await _photo_or_404(session, photo_id, lock=True)
    if photo.withdrawn_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The photo was already withdrawn")
    photo.withdrawn_at = datetime.now(UTC)
    photo.withdrawn_by_user_id = context.user_id
    photo.withdrawn_reason = payload.reason.strip()
    await session.flush()
    await session.refresh(photo)
    await _audit(session, context, "observation.photo_withdrawn", photo, reason=photo.withdrawn_reason)
    return _response(photo)
