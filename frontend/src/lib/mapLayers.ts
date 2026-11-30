import type { FeatureCollection } from "geojson";
import type { FillLayerSpecification, LineLayerSpecification } from "maplibre-gl";

export const SOURCE_ID = "flight-data";

interface LayerStyle {
  fill?: FillLayerSpecification["paint"];
  line?: LineLayerSpecification["paint"];
}

export const LAYER_STYLE: Record<string, LayerStyle> = {
  field_boundary: {
    fill: { "fill-color": "#2563eb", "fill-opacity": 0.08 },
    line: { "line-color": "#2563eb", "line-width": 2 },
  },
  flight_route: {
    line: { "line-color": "#dc2626", "line-width": 2 },
  },
  calculated_coverage: {
    fill: { "fill-color": "#16a34a", "fill-opacity": 0.25 },
    line: { "line-color": "#16a34a", "line-width": 1 },
  },
  // Job-level parcel coverage (GET /jobs/{id}/parcel-coverage).
  parcel_boundary: {
    line: { "line-color": "#2563eb", "line-width": 2 },
  },
  parcel_covered: {
    fill: { "fill-color": "#16a34a", "fill-opacity": 0.3 },
  },
  parcel_uncovered: {
    fill: { "fill-color": "#f59e0b", "fill-opacity": 0.55 },
    line: { "line-color": "#b45309", "line-width": 1 },
  },
  sprayed_outside: {
    fill: { "fill-color": "#dc2626", "fill-opacity": 0.45 },
    line: { "line-color": "#991b1b", "line-width": 1 },
  },
};

export type FlightMapLayer = FillLayerSpecification | LineLayerSpecification;

// Builds the MapLibre layer specs for whatever `layer` property values are
// actually present in the GeoJSON (ARCHITECTURE.md §16: never render a layer
// the API did not return data for). Pure and independent of any live map
// instance, so it can be regression-tested without a WebGL context - this is
// the one place a layer (e.g. flight_route) could go missing silently, via a
// layer-name mismatch or a LAYER_STYLE gap, regardless of its geometry type.
export function buildLayerSpecs(
  geojson: FeatureCollection,
  layerStyles: Record<string, LayerStyle> = LAYER_STYLE
): FlightMapLayer[] {
  const layersPresent = new Set(
    geojson.features
      .map((f) => f.properties?.layer as string | undefined)
      .filter((layerName): layerName is string => Boolean(layerName))
  );

  const specs: FlightMapLayer[] = [];
  for (const layerName of layersPresent) {
    const style = layerStyles[layerName];
    if (!style) continue;
    if (style.fill) {
      specs.push({
        id: `${layerName}-fill`,
        type: "fill",
        source: SOURCE_ID,
        filter: ["==", ["get", "layer"], layerName],
        paint: style.fill,
      });
    }
    if (style.line) {
      specs.push({
        id: `${layerName}-line`,
        type: "line",
        source: SOURCE_ID,
        filter: ["==", ["get", "layer"], layerName],
        paint: style.line,
      });
    }
  }
  return specs;
}
