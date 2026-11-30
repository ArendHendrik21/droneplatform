"""Find the Dutch parcel at a point in BRP Gewaspercelen (RVO via PDOK,
public domain), so an operator can take a property boundary from the
register instead of drawing it.

The register is published through PDOK's OGC API Features endpoint
(Settings.brp_parcels_url); a small bounding box around the point is
requested and the parcel polygon that contains the point is chosen.
Landscape elements (ditches, hedges) are BRP features too and are skipped.
BRP is a crop register: it has no official parcel identifier, so the
property's parcel reference is not filled from it.
"""

from dataclasses import dataclass
from typing import Any

import httpx
from shapely.geometry import MultiPolygon, Point, Polygon, shape
from shapely.geometry.base import BaseGeometry

from app.config.settings import get_settings

# The Netherlands, generously: BRP covers nothing outside it.
NL_BOUNDS = (3.2, 50.7, 7.3, 53.7)  # min lon, min lat, max lon, max lat
_SEARCH_HALF_SIZE_DEG = 0.0015  # ~100-170 m around the point
_TIMEOUT_S = 15.0


class BrpUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BrpParcel:
    geometry: BaseGeometry  # Polygon or MultiPolygon, WGS84
    feature_id: str | None
    category: str | None
    crop: str | None
    crop_code: int | None
    year: int | None
    status: str | None

    def source_reference(self) -> str:
        """What goes on the boundary version, so it stays traceable."""
        parts = [f"BRP Gewaspercelen {self.year or '?'}"]
        if self.status:
            parts[0] += f" ({self.status.lower()})"
        if self.crop:
            parts.append(f"{self.crop}" + (f" ({self.crop_code})" if self.crop_code is not None else ""))
        if self.feature_id:
            parts.append(f"id {self.feature_id}")
        return ", ".join(parts)[:300]


def within_netherlands(longitude: float, latitude: float) -> bool:
    min_lon, min_lat, max_lon, max_lat = NL_BOUNDS
    return min_lon <= longitude <= max_lon and min_lat <= latitude <= max_lat


async def _get_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    """The one network call; tests replace it."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_S) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise BrpUnavailableError(f"BRP Gewaspercelen (PDOK) could not be reached: {exc}") from exc


def _as_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return None


def pick_parcel(features: list[dict[str, Any]], point: Point) -> BrpParcel | None:
    """The smallest non-landscape-element parcel containing the point."""
    candidates: list[tuple[float, BrpParcel]] = []
    for feature in features:
        props = feature.get("properties") or {}
        if props.get("category") == "Landschapselement":
            continue
        try:
            geometry = shape(feature["geometry"])
        except (KeyError, TypeError, ValueError):
            continue
        if not isinstance(geometry, Polygon | MultiPolygon) or not geometry.is_valid:
            continue
        if not geometry.covers(point):
            continue
        crop_code = _as_int(props.get("gewascode"))
        year = _as_int(props.get("jaar"))
        candidates.append(
            (
                geometry.area,
                BrpParcel(
                    geometry=geometry,
                    feature_id=str(feature["id"]) if feature.get("id") is not None else None,
                    category=props.get("category"),
                    crop=props.get("gewas"),
                    crop_code=crop_code,
                    year=year,
                    status=props.get("status"),
                ),
            )
        )
    if not candidates:
        return None
    return min(candidates, key=lambda c: c[0])[1]


async def find_brp_parcel(longitude: float, latitude: float) -> BrpParcel | None:
    d = _SEARCH_HALF_SIZE_DEG
    data = await _get_json(
        get_settings().brp_parcels_url,
        {
            "f": "json",
            "bbox": f"{longitude - d:.6f},{latitude - d:.6f},{longitude + d:.6f},{latitude + d:.6f}",
            "limit": 100,
        },
    )
    return pick_parcel(list(data.get("features") or []), Point(longitude, latitude))
