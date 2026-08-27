"""Coverage analysis (FLIGHT_DATA_SPEC.md §12). Coverage is a calculated
concept, never invented: if a required assumption (route geometry, swath
width) is unavailable, the corresponding result field stays None with an
explanatory warning rather than a guessed number.
"""

from dataclasses import dataclass

from shapely.geometry.base import BaseGeometry

from app.geospatial.crs import project_for_calculation, reproject_to_wgs84

ALGORITHM_VERSION = 1


@dataclass(slots=True)
class CoverageResult:
    field_area_m2: float | None = None
    covered_area_m2: float | None = None
    coverage_percentage: float | None = None
    uncovered_area_m2: float | None = None
    calculation_crs: str | None = None
    coverage_geometry: BaseGeometry | None = None  # in WGS84, for map display
    algorithm_version: int = ALGORITHM_VERSION
    warnings: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


def analyze_coverage(
    *,
    route_geometry_wgs84: BaseGeometry | None,
    field_boundary_geometry_wgs84: BaseGeometry | None,
    swath_width_m: float | None,
) -> CoverageResult:
    result = CoverageResult()

    if field_boundary_geometry_wgs84 is None and route_geometry_wgs84 is None:
        result.warnings.append("coverage_unavailable: no route or field boundary geometry")
        return result

    # Pick one calculation CRS for the whole analysis, based on whichever
    # geometry is available (they describe the same field, so either centroid
    # selects an equivalent UTM zone).
    reference_geometry = field_boundary_geometry_wgs84 or route_geometry_wgs84
    _, calc_epsg = project_for_calculation(reference_geometry)
    result.calculation_crs = f"EPSG:{calc_epsg}"

    field_projected = None
    if field_boundary_geometry_wgs84 is not None:
        field_projected, _ = project_for_calculation(field_boundary_geometry_wgs84)
        result.field_area_m2 = field_projected.area
    else:
        result.warnings.append("field_area_unavailable: no field boundary geometry")

    if route_geometry_wgs84 is None:
        result.warnings.append("coverage_unavailable: no route geometry")
        return result

    if swath_width_m is None:
        result.warnings.append(
            "coverage_unavailable: application/swath width not present in source data - "
            "not calculated rather than assumed"
        )
        return result

    route_projected, _ = project_for_calculation(route_geometry_wgs84)
    coverage_projected = route_projected.buffer(swath_width_m / 2, cap_style="flat")

    if field_projected is not None:
        coverage_projected = coverage_projected.intersection(field_projected)

    result.covered_area_m2 = coverage_projected.area

    if result.field_area_m2:
        result.coverage_percentage = min(
            100.0, (result.covered_area_m2 / result.field_area_m2) * 100
        )
        result.uncovered_area_m2 = max(0.0, result.field_area_m2 - result.covered_area_m2)
    else:
        result.warnings.append(
            "coverage_percentage_unavailable: field area unknown, cannot compute a percentage"
        )

    result.coverage_geometry = reproject_to_wgs84(coverage_projected, calc_epsg)

    return result
