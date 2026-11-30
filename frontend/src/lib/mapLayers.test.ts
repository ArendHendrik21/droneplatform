import { describe, expect, it } from "vitest";
import type { FeatureCollection } from "geojson";
import { LAYER_STYLE, SOURCE_ID, buildLayerSpecs } from "./mapLayers";

// Regression coverage for "the map cannot silently render an empty route":
// buildLayerSpecs is the one place a layer goes on/off the map, keyed only by
// feature.properties.layer - it does not branch on geometry type at all, so a
// MultiLineString route is exactly as likely to go missing here as any other
// shape. These tests pin the mapping to a known-good real /flights/{id}/map
// response shape so a future LAYER_STYLE edit or layer-name typo is caught.
describe("buildLayerSpecs", () => {
  it("always produces a line layer for a flight_route feature, regardless of its geometry type", () => {
    const geojson: FeatureCollection = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { layer: "flight_route" },
          geometry: {
            type: "MultiLineString",
            coordinates: [
              [
                [5.1205, 52.0905],
                [5.1245, 52.0905],
              ],
            ],
          },
        },
      ],
    };

    const layers = buildLayerSpecs(geojson);

    expect(layers).toHaveLength(1);
    expect(layers[0]).toMatchObject({
      id: "flight_route-line",
      type: "line",
      source: SOURCE_ID,
      filter: ["==", ["get", "layer"], "flight_route"],
    });
  });

  it("produces both a fill and a line layer for field_boundary/calculated_coverage", () => {
    const geojson: FeatureCollection = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { layer: "field_boundary" },
          geometry: { type: "MultiPolygon", coordinates: [] },
        },
      ],
    };

    const layers = buildLayerSpecs(geojson);

    expect(layers.map((l) => l.id).sort()).toEqual(["field_boundary-fill", "field_boundary-line"]);
  });

  it("skips a layer name with no LAYER_STYLE entry rather than throwing", () => {
    const geojson: FeatureCollection = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { layer: "some_future_layer_not_yet_styled" },
          geometry: { type: "Point", coordinates: [0, 0] },
        },
      ],
    };

    expect(buildLayerSpecs(geojson)).toEqual([]);
  });

  it("ignores features with no layer property", () => {
    const geojson: FeatureCollection = {
      type: "FeatureCollection",
      features: [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: [0, 0] } }],
    };

    expect(buildLayerSpecs(geojson)).toEqual([]);
  });

  // Real shape returned by GET /flights/{id}/map for a DJI Agras flight with
  // a two-part route (planned route + gx:Track) - captured during live
  // browser verification. Every layer here must end up on the map: this is
  // the "silent empty route" case a geometry-shape regression would produce.
  it("matches the full real backend response shape: field boundary + multi-part route + coverage", () => {
    const geojson: FeatureCollection = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { layer: "field_boundary", source: "flight_source" },
          geometry: {
            type: "MultiPolygon",
            coordinates: [
              [
                [
                  [5.12, 52.09],
                  [5.125, 52.09],
                  [5.125, 52.093],
                  [5.12, 52.093],
                  [5.12, 52.09],
                ],
              ],
            ],
          },
        },
        {
          type: "Feature",
          properties: { layer: "flight_route", source: "flight_source" },
          geometry: {
            type: "MultiLineString",
            coordinates: [
              [
                [5.1205, 52.0905],
                [5.1245, 52.0905],
                [5.1245, 52.091],
                [5.1205, 52.091],
                [5.1205, 52.0915],
                [5.1245, 52.0915],
              ],
              [
                [5.1205, 52.0905],
                [5.1245, 52.0905],
                [5.1245, 52.091],
                [5.1205, 52.091],
              ],
            ],
          },
        },
        {
          type: "Feature",
          properties: { layer: "calculated_coverage", source: "calculated" },
          geometry: {
            type: "MultiPolygon",
            coordinates: [
              [
                [
                  [5.1205, 52.0905],
                  [5.1245, 52.0905],
                  [5.1245, 52.091],
                  [5.1205, 52.091],
                  [5.1205, 52.0905],
                ],
              ],
            ],
          },
        },
      ],
    };

    const layers = buildLayerSpecs(geojson);

    expect(layers.map((l) => l.id).sort()).toEqual([
      "calculated_coverage-fill",
      "calculated_coverage-line",
      "field_boundary-fill",
      "field_boundary-line",
      "flight_route-line",
    ]);
    // The route must be a "line" layer specifically - a fill layer would
    // silently render nothing for a MultiLineString geometry.
    const routeLayer = layers.find((l) => l.id === "flight_route-line");
    expect(routeLayer?.type).toBe("line");
    expect(routeLayer?.paint).toEqual(LAYER_STYLE.flight_route.line);
  });
});

describe("observation markers", () => {
  it("draws a point observation as a circle on top, and an area as a dashed outline", () => {
    const layers = buildLayerSpecs({
      type: "FeatureCollection",
      features: [
        { type: "Feature", properties: { layer: "observation" }, geometry: { type: "Point", coordinates: [5.7, 52.5] } },
      ],
    });
    expect(layers.map((l) => l.type)).toEqual(["fill", "line", "circle"]);
    expect(layers[2]).toMatchObject({
      id: "observation-circle",
      filter: ["all", ["==", ["get", "layer"], "observation"], ["==", ["geometry-type"], "Point"]],
    });
  });
});
