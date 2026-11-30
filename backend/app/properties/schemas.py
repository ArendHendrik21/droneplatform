import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.properties.models import PropertyBoundarySource


class PropertyCreateRequest(BaseModel):
    name: str
    parcel_reference: str | None = Field(default=None, max_length=200)


class PropertyUpdateRequest(BaseModel):
    name: str | None = None
    parcel_reference: str | None = Field(default=None, max_length=200)
    location_code: str | None = Field(default=None, pattern=r"^[A-Z]{2}(-[A-Z0-9]{1,3})?$")

    @field_validator("parcel_reference")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None


class PropertyBoundarySummary(BaseModel):
    """Embedded in PropertyResponse - just enough to show "does this property
    have a boundary, and how big is it" without a second request. Full
    geometry is fetched separately via GET /properties/{id}/boundary/geojson
    (ARCHITECTURE.md §16 map pattern - geometry is map data, not list data).
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version: int
    area_m2: float
    source_type: PropertyBoundarySource
    created_at: datetime


class PropertyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    parcel_reference: str | None = None
    location_code: str | None = None
    current_boundary: PropertyBoundarySummary | None = None


class PropertyBoundaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    property_id: uuid.UUID
    version: int
    source_type: PropertyBoundarySource
    source_flight_id: uuid.UUID | None
    source_reference: str | None = None
    area_m2: float
    calculation_method: str
    calculation_version: int
    calculation_crs: str
    created_by_user_id: uuid.UUID | None
    created_at: datetime
    superseded_at: datetime | None


class BrpBoundaryRequest(BaseModel):
    """A point inside the parcel, WGS84 (e.g. copied from a map app)."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class DrawBoundaryRequest(BaseModel):
    """A single GeoJSON Polygon or MultiPolygon geometry, in WGS84 (the only
    CRS the map/draw tool ever produces - FLIGHT_DATA_SPEC.md §10)."""

    geometry: dict


class ImportBoundaryRequest(BaseModel):
    """Same shape as DrawBoundaryRequest - the distinction is only
    source_type (drawn vs imported) recorded on the resulting version, not
    the request body, since both submit the identical GeoJSON geometry shape.
    """

    geometry: dict


class DeriveBoundaryFromFlightRequest(BaseModel):
    flight_id: uuid.UUID
