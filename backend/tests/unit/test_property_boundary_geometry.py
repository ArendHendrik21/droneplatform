"""app.properties.service.parse_boundary_geometry - pure validation/
normalization logic, no database required (docs/adr/0004-property-boundary.md)."""

import pytest

from app.properties.service import InvalidBoundaryGeometryError, parse_boundary_geometry

_VALID_POLYGON = {
    "type": "Polygon",
    "coordinates": [[[5.12, 52.09], [5.13, 52.09], [5.13, 52.10], [5.12, 52.10], [5.12, 52.09]]],
}

_VALID_MULTIPOLYGON = {
    "type": "MultiPolygon",
    "coordinates": [
        [[[5.12, 52.09], [5.13, 52.09], [5.13, 52.10], [5.12, 52.10], [5.12, 52.09]]],
        [[[5.20, 52.20], [5.21, 52.20], [5.21, 52.21], [5.20, 52.21], [5.20, 52.20]]],
    ],
}


def test_polygon_is_normalized_to_multipolygon() -> None:
    geometry = parse_boundary_geometry(_VALID_POLYGON)
    assert geometry.geom_type == "MultiPolygon"
    assert len(geometry.geoms) == 1


def test_multipolygon_is_accepted_as_is() -> None:
    geometry = parse_boundary_geometry(_VALID_MULTIPOLYGON)
    assert geometry.geom_type == "MultiPolygon"
    assert len(geometry.geoms) == 2


def test_linestring_is_rejected() -> None:
    with pytest.raises(InvalidBoundaryGeometryError, match="Polygon or MultiPolygon"):
        parse_boundary_geometry({"type": "LineString", "coordinates": [[5.12, 52.09], [5.13, 52.10]]})


def test_point_is_rejected() -> None:
    with pytest.raises(InvalidBoundaryGeometryError, match="Polygon or MultiPolygon"):
        parse_boundary_geometry({"type": "Point", "coordinates": [5.12, 52.09]})


def test_self_intersecting_polygon_is_rejected() -> None:
    bowtie = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]],
    }
    with pytest.raises(InvalidBoundaryGeometryError):
        parse_boundary_geometry(bowtie)


def test_malformed_geometry_dict_is_rejected() -> None:
    with pytest.raises(InvalidBoundaryGeometryError, match="Could not parse"):
        parse_boundary_geometry({"type": "Polygon", "coordinates": "not-a-list"})
