import type { FeatureCollection, Geometry } from "geojson";

// Pulls every [lng, lat] position out of a GeoJSON geometry, regardless of
// type - used to fit the map to whatever geometry a flight actually has
// (FlightMap.tsx). Each GeoJSON type nests its `coordinates` array to a
// different, fixed depth (see the RFC 7946 spec) - Polygon/MultiLineString
// are arrays-of-rings-of-positions (3 levels), MultiPolygon is one level
// deeper (array of polygons, each an array of rings), LineString is one
// level shallower (a single ring). A single blanket `.flat()` is only
// correct for one of those depths; this switches on `geom.type` instead of
// guessing, so it does not silently produce garbage for any of them.
export function extractPositions(geometry: Geometry | null | undefined): [number, number][] {
  if (!geometry) return [];
  switch (geometry.type) {
    case "Point":
      return [geometry.coordinates as [number, number]];
    case "MultiPoint":
    case "LineString":
      return geometry.coordinates as [number, number][];
    case "Polygon":
    case "MultiLineString":
      return (geometry.coordinates as [number, number][][]).flat();
    case "MultiPolygon":
      return (geometry.coordinates as [number, number][][][]).flat(2);
    case "GeometryCollection":
      return geometry.geometries.flatMap(extractPositions);
    default:
      return [];
  }
}

export type BoundsTuple = [[number, number], [number, number]];

// Returns [[minLng, minLat], [maxLng, maxLat]], or null if the collection
// has no usable coordinates - the caller decides what "no bounds" means
// (FlightMap.tsx currently just leaves the default view in that case).
export function computeBounds(geojson: FeatureCollection): BoundsTuple | null {
  let minLng = Infinity;
  let minLat = Infinity;
  let maxLng = -Infinity;
  let maxLat = -Infinity;
  let hasCoords = false;

  for (const feature of geojson.features) {
    for (const [lng, lat] of extractPositions(feature.geometry)) {
      hasCoords = true;
      if (lng < minLng) minLng = lng;
      if (lat < minLat) minLat = lat;
      if (lng > maxLng) maxLng = lng;
      if (lat > maxLat) maxLat = lat;
    }
  }

  return hasCoords
    ? [
        [minLng, minLat],
        [maxLng, maxLat],
      ]
    : null;
}
