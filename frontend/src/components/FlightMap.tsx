"use client";

import { useEffect, useRef } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { FeatureCollection } from "geojson";

const LAYER_STYLE: Record<string, { line?: object; fill?: object }> = {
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
};

// The map only ever renders layers the API actually returned data for
// (ARCHITECTURE.md §16: "must not show unavailable data as if it exists").
export default function FlightMap({ geojson }: { geojson: FeatureCollection }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: {
        version: 8,
        sources: {},
        layers: [{ id: "background", type: "background", paint: { "background-color": "#f3f4f6" } }],
      },
      center: [0, 0],
      zoom: 2,
    });
    mapRef.current = map;

    map.on("load", () => {
      map.addSource("flight-data", { type: "geojson", data: geojson });

      const layersPresent = new Set(
        geojson.features.map((f) => f.properties?.layer as string).filter(Boolean)
      );

      for (const layerName of layersPresent) {
        const style = LAYER_STYLE[layerName];
        if (!style) continue;
        if (style.fill) {
          map.addLayer({
            id: `${layerName}-fill`,
            type: "fill",
            source: "flight-data",
            filter: ["==", ["get", "layer"], layerName],
            paint: style.fill as maplibregl.FillLayerSpecification["paint"],
          });
        }
        if (style.line) {
          map.addLayer({
            id: `${layerName}-line`,
            type: "line",
            source: "flight-data",
            filter: ["==", ["get", "layer"], layerName],
            paint: style.line as maplibregl.LineLayerSpecification["paint"],
          });
        }
      }

      const bounds = new maplibregl.LngLatBounds();
      let hasCoords = false;
      for (const feature of geojson.features) {
        const geom = feature.geometry;
        if (!geom) continue;
        const coordsArrays: number[][][] =
          geom.type === "MultiLineString" || geom.type === "MultiPolygon"
            ? (geom.coordinates as number[][][][]).flat()
            : geom.type === "LineString" || geom.type === "Polygon"
              ? (geom.coordinates as number[][][])
              : [];
        for (const ring of coordsArrays) {
          for (const coord of ring) {
            bounds.extend(coord as [number, number]);
            hasCoords = true;
          }
        }
      }
      if (hasCoords) {
        map.fitBounds(bounds, { padding: 40, animate: false });
      }
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [geojson]);

  if (geojson.features.length === 0) {
    return (
      <div className="flex h-96 items-center justify-center rounded-md border border-gray-200 bg-gray-50 text-sm text-gray-500">
        No map data available for this flight yet.
      </div>
    );
  }

  return <div ref={containerRef} className="h-96 w-full rounded-md border border-gray-200" />;
}
