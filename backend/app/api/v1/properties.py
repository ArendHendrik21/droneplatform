import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from geoalchemy2.shape import to_shape
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.flights.normalization.models import Flight
from app.properties import brp
from app.properties import service as boundary_service
from app.properties.models import Property, PropertyBoundary, PropertyBoundarySource
from app.properties.schemas import (
    BrpBoundaryRequest,
    DeriveBoundaryFromFlightRequest,
    DrawBoundaryRequest,
    ImportBoundaryRequest,
    PropertyBoundaryResponse,
    PropertyBoundarySummary,
    PropertyCreateRequest,
    PropertyResponse,
    PropertyUpdateRequest,
)
from app.properties.service import InvalidBoundaryGeometryError
from app.shared.db import get_db_session

router = APIRouter(prefix="/properties", tags=["properties"])


def _to_response(property_: Property, boundary) -> PropertyResponse:
    return PropertyResponse(
        id=property_.id,
        name=property_.name,
        parcel_reference=property_.parcel_reference,
        location_code=property_.location_code,
        current_boundary=(
            PropertyBoundarySummary.model_validate(boundary) if boundary is not None else None
        ),
    )


@router.get("", response_model=list[PropertyResponse])
async def list_properties(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[PropertyResponse]:
    properties = (
        (
            await session.execute(
                select(Property).order_by(Property.name).limit(limit).offset(offset)
            )
        )
        .scalars()
        .all()
    )
    boundaries = await boundary_service.get_current_boundaries_for_properties(
        session, property_ids=[p.id for p in properties]
    )
    return [_to_response(p, boundaries.get(p.id)) for p in properties]


@router.post("", response_model=PropertyResponse, status_code=status.HTTP_201_CREATED)
async def create_property(
    payload: PropertyCreateRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PropertyResponse:
    property_ = Property(
        organization_id=context.organization_id,
        name=payload.name,
        parcel_reference=(payload.parcel_reference or "").strip() or None,
    )
    session.add(property_)
    await session.flush()
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="property.created",
        entity_type="property",
        entity_id=property_.id,
        detail={"name": property_.name},
    )
    return _to_response(property_, None)


async def _get_property_or_404(session: AsyncSession, property_id: uuid.UUID) -> Property:
    property_ = await session.get(Property, property_id)
    if property_ is None:
        # RLS already guarantees this can never return another organization's
        # property (SECURITY.md §16: a missing row and a cross-tenant row
        # look identical here on purpose).
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Property not found")
    return property_


@router.get("/{property_id}", response_model=PropertyResponse)
async def get_property(
    property_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PropertyResponse:
    property_ = await _get_property_or_404(session, property_id)
    boundary = await boundary_service.get_current_boundary(session, property_id=property_id)
    return _to_response(property_, boundary)


@router.patch("/{property_id}", response_model=PropertyResponse)
async def update_property(
    property_id: uuid.UUID,
    payload: PropertyUpdateRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PropertyResponse:
    property_ = await _get_property_or_404(session, property_id)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(property_, field, value)

    if changes:
        await record_audit_event(
            session,
            organization_id=context.organization_id,
            actor_user_id=context.user_id,
            event_type="property.updated",
            entity_type="property",
            entity_id=property_.id,
            detail={"fields": sorted(changes)},
        )
    boundary = await boundary_service.get_current_boundary(session, property_id=property_id)
    return _to_response(property_, boundary)


async def _record_boundary_created(
    session: AsyncSession, context: RequestContext, boundary
) -> None:
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="property.boundary_created",
        entity_type="property",
        entity_id=boundary.property_id,
        detail={
            "property_boundary_id": str(boundary.id),
            "version": boundary.version,
            "source_type": boundary.source_type.value,
            "area_m2": boundary.area_m2,
        },
    )


@router.post(
    "/{property_id}/boundary/draw",
    response_model=PropertyBoundaryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def draw_property_boundary(
    property_id: uuid.UUID,
    payload: DrawBoundaryRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PropertyBoundary:
    await _get_property_or_404(session, property_id)
    try:
        geometry = boundary_service.parse_boundary_geometry(payload.geometry)
    except InvalidBoundaryGeometryError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    boundary = await boundary_service.create_boundary_version(
        session,
        organization_id=context.organization_id,
        property_id=property_id,
        geometry_wgs84=geometry,
        source_type=PropertyBoundarySource.DRAWN,
        created_by_user_id=context.user_id,
    )
    await _record_boundary_created(session, context, boundary)
    return boundary


@router.post(
    "/{property_id}/boundary/import",
    response_model=PropertyBoundaryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_property_boundary(
    property_id: uuid.UUID,
    payload: ImportBoundaryRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PropertyBoundary:
    await _get_property_or_404(session, property_id)
    try:
        geometry = boundary_service.parse_boundary_geometry(payload.geometry)
    except InvalidBoundaryGeometryError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    boundary = await boundary_service.create_boundary_version(
        session,
        organization_id=context.organization_id,
        property_id=property_id,
        geometry_wgs84=geometry,
        source_type=PropertyBoundarySource.IMPORTED,
        created_by_user_id=context.user_id,
    )
    await _record_boundary_created(session, context, boundary)
    return boundary


@router.post(
    "/{property_id}/boundary/from-brp",
    response_model=PropertyBoundaryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_property_boundary_from_brp(
    property_id: uuid.UUID,
    payload: BrpBoundaryRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PropertyBoundary:
    """Take the boundary from BRP Gewaspercelen: the registered parcel that
    contains the given point (app/properties/brp.py). Imported as a new
    boundary version with the register edition and id in
    `source_reference`, like any other import (ADR 0004 §3: new version,
    never mutate). Netherlands only."""
    await _get_property_or_404(session, property_id)
    if not brp.within_netherlands(payload.longitude, payload.latitude):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="BRP Gewaspercelen covers the Netherlands only (check that latitude and longitude "
            "are not swapped)",
        )
    try:
        parcel = await brp.find_brp_parcel(payload.longitude, payload.latitude)
    except brp.BrpUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    if parcel is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No registered BRP parcel at this point (it may be a road, ditch or yard)",
        )
    try:
        geometry = boundary_service.parse_boundary_geometry(mapping(parcel.geometry))
    except InvalidBoundaryGeometryError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    boundary = await boundary_service.create_boundary_version(
        session,
        organization_id=context.organization_id,
        property_id=property_id,
        geometry_wgs84=geometry,
        source_type=PropertyBoundarySource.IMPORTED,
        created_by_user_id=context.user_id,
        source_reference=parcel.source_reference(),
    )
    await _record_boundary_created(session, context, boundary)
    return boundary


@router.post(
    "/{property_id}/boundary/derive-from-flight",
    response_model=PropertyBoundaryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def derive_property_boundary_from_flight(
    property_id: uuid.UUID,
    payload: DeriveBoundaryFromFlightRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> PropertyBoundary:
    await _get_property_or_404(session, property_id)
    flight = await session.get(Flight, payload.flight_id)
    if flight is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Flight not found")
    if flight.field_boundary_geometry is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This flight has no field boundary to derive a property boundary from",
        )

    geometry = boundary_service.parse_boundary_geometry(
        mapping(to_shape(flight.field_boundary_geometry))
    )
    boundary = await boundary_service.create_boundary_version(
        session,
        organization_id=context.organization_id,
        property_id=property_id,
        geometry_wgs84=geometry,
        source_type=PropertyBoundarySource.DERIVED_FROM_FLIGHT,
        created_by_user_id=context.user_id,
        source_flight_id=flight.id,
    )
    await _record_boundary_created(session, context, boundary)
    return boundary


@router.get("/{property_id}/boundary/history", response_model=list[PropertyBoundaryResponse])
async def get_property_boundary_history(
    property_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[PropertyBoundary]:
    await _get_property_or_404(session, property_id)
    return await boundary_service.list_boundary_history(session, property_id=property_id)


@router.get("/{property_id}/boundary/geojson")
async def get_property_boundary_geojson(
    property_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    """GeoJSON FeatureCollection for the map (ARCHITECTURE.md §16) - same
    shape as GET /flights/{id}/map, so the existing frontend map/layer
    pipeline (frontend/src/lib/mapLayers.ts) renders it unchanged. Empty
    FeatureCollection, not a 404, when the property has no boundary yet -
    "no data" is a valid map state, not an error (ARCHITECTURE.md §16).
    """
    await _get_property_or_404(session, property_id)
    boundary = await boundary_service.get_current_boundary(session, property_id=property_id)
    if boundary is None:
        return {"type": "FeatureCollection", "features": []}

    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "layer": "field_boundary",
                    "source": boundary.source_type.value,
                    "property_boundary_id": str(boundary.id),
                    "version": boundary.version,
                },
                "geometry": mapping(to_shape(boundary.geometry)),
            }
        ],
    }
