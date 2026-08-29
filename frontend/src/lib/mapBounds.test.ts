import { describe, expect, it } from "vitest";
import type { FeatureCollection } from "geojson";
import { computeBounds, extractPositions } from "./mapBounds";

// Regression test: discovered via real browser verification against a real
// Flight's /map response (FlightMap crashed with "Cannot use 'in' operator
// to search for 'lng' in <number>" - a MultiLineString's coordinates were
// under-flattened by one level relative to what the old bounds-fitting loop
// expected, so it fed bare numbers into LngLatBounds.extend() instead of
// [lng, lat] pairs). This is exactly the shape a real DJI flight's route
// produces (a planned-route line + a gx:Track line = two parts).
describe("extractPositions", () => {
  it("does not under-flatten a MultiLineString with multiple parts (the discovered bug)", () => {
    const positions = extractPositions({
      type: "MultiLineString",
      coordinates: [
        [
          [5.1205, 52.0905],
          [5.1245, 52.0905],
        ],
        [
          [5.1205, 52.091],
          [5.1245, 52.091],
        ],
      ],
    });
    expect(positions).toEqual([
      [5.1205, 52.0905],
      [5.1245, 52.0905],
      [5.1205, 52.091],
      [5.1245, 52.091],
    ]);
  });

  it("flattens a MultiPolygon (one level deeper than MultiLineString) correctly", () => {
    const positions = extractPositions({
      type: "MultiPolygon",
      coordinates: [
        [
          [
            [5.12, 52.09],
            [5.125, 52.09],
            [5.125, 52.093],
            [5.12, 52.09],
          ],
        ],
      ],
    });
    expect(positions).toEqual([
      [5.12, 52.09],
      [5.125, 52.09],
      [5.125, 52.093],
      [5.12, 52.09],
    ]);
  });

  it("handles a plain LineString and Polygon (one level shallower than their Multi- forms)", () => {
    expect(
      extractPositions({
        type: "LineString",
        coordinates: [
          [1, 2],
          [3, 4],
        ],
      })
    ).toEqual([
      [1, 2],
      [3, 4],
    ]);

    expect(
      extractPositions({
        type: "Polygon",
        coordinates: [
          [
            [1, 2],
            [3, 4],
            [1, 2],
          ],
        ],
      })
    ).toEqual([
      [1, 2],
      [3, 4],
      [1, 2],
    ]);
  });

  it("returns an empty array for a null/undefined geometry", () => {
    expect(extractPositions(null)).toEqual([]);
    expect(extractPositions(undefined)).toEqual([]);
  });
});

describe("computeBounds", () => {
  it("computes the min/max envelope across every feature", () => {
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
                [5.12, 52.09],
                [5.13, 52.1],
              ],
            ],
          },
        },
        {
          type: "Feature",
          properties: { layer: "field_boundary" },
          geometry: {
            type: "MultiPolygon",
            coordinates: [[[[5.1, 52.08], [5.14, 52.08], [5.14, 52.11], [5.1, 52.08]]]],
          },
        },
      ],
    };

    expect(computeBounds(geojson)).toEqual([
      [5.1, 52.08],
      [5.14, 52.11],
    ]);
  });

  it("returns null for an empty feature collection rather than a degenerate bounds", () => {
    expect(computeBounds({ type: "FeatureCollection", features: [] })).toBeNull();
  });

  // Real shape returned by GET /flights/{id}/map for a DJI Agras flight with
  // a two-part route (planned route + gx:Track) - captured during live
  // browser verification. Pins the exact combination (MultiPolygon +
  // MultiLineString + MultiPolygon) that previously crashed computeBounds.
  it("computes correct bounds for the full real backend response shape", () => {
    const geojson: FeatureCollection = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { layer: "field_boundary" },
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
          properties: { layer: "flight_route" },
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
          properties: { layer: "calculated_coverage" },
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

    expect(computeBounds(geojson)).toEqual([
      [5.12, 52.09],
      [5.125, 52.093],
    ]);
  });
});
