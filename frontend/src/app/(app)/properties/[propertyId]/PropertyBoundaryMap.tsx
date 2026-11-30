"use client";

import { useEffect, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import MapboxDraw from "@mapbox/mapbox-gl-draw";
import "@mapbox/mapbox-gl-draw/dist/mapbox-gl-draw.css";
import type { FeatureCollection, Geometry } from "geojson";
import { computeBounds } from "@/lib/mapBounds";
import { BasemapToggle, baseStyle } from "@/lib/basemap";
import { configureMaplibreWorker } from "@/lib/maplibreWorker";

// mapbox-gl-draw's bundled default theme (node_modules/@mapbox/mapbox-gl-draw/src/lib/theme.js)
// fails to load under MapLibre GL JS v6: its "gl-draw-lines" layer's
// line-dasharray uses a bare array as a `case` expression branch
// ("Expression name must be a string, but found number instead"), which
// Mapbox GL's looser validator accepts but MapLibre's does not. Reproduced
// directly in the browser console. This is a faithful copy of that theme
// with only the dasharray arrays wrapped in ["literal", ...] to satisfy
// MapLibre's stricter validation, plus the app's existing field_boundary
// blue (#2563eb, frontend/src/lib/mapLayers.ts) instead of the default
// teal/orange, for visual consistency with the rest of the map.
const FIELD_BLUE = "#2563eb";
const ACTIVE_ORANGE = "#f97316";
const DRAW_STYLES = [
  {
    id: "gl-draw-polygon-fill",
    type: "fill",
    filter: ["all", ["==", "$type", "Polygon"]],
    paint: {
      "fill-color": ["case", ["==", ["get", "active"], "true"], ACTIVE_ORANGE, FIELD_BLUE],
      "fill-opacity": 0.1,
    },
  },
  {
    id: "gl-draw-lines",
    type: "line",
    filter: ["any", ["==", "$type", "LineString"], ["==", "$type", "Polygon"]],
    layout: { "line-cap": "round", "line-join": "round" },
    paint: {
      "line-color": ["case", ["==", ["get", "active"], "true"], ACTIVE_ORANGE, FIELD_BLUE],
      "line-dasharray": [
        "case",
        ["==", ["get", "active"], "true"], ["literal", [0.2, 2]],
        ["literal", [2, 0]],
      ],
      "line-width": 2,
    },
  },
  {
    id: "gl-draw-point-outer",
    type: "circle",
    filter: ["all", ["==", "$type", "Point"], ["==", "meta", "feature"]],
    paint: { "circle-radius": ["case", ["==", ["get", "active"], "true"], 7, 5], "circle-color": "#fff" },
  },
  {
    id: "gl-draw-point-inner",
    type: "circle",
    filter: ["all", ["==", "$type", "Point"], ["==", "meta", "feature"]],
    paint: {
      "circle-radius": ["case", ["==", ["get", "active"], "true"], 5, 3],
      "circle-color": ["case", ["==", ["get", "active"], "true"], ACTIVE_ORANGE, FIELD_BLUE],
    },
  },
  {
    id: "gl-draw-vertex-outer",
    type: "circle",
    filter: ["all", ["==", "$type", "Point"], ["==", "meta", "vertex"], ["!=", "mode", "simple_select"]],
    paint: { "circle-radius": ["case", ["==", ["get", "active"], "true"], 7, 5], "circle-color": "#fff" },
  },
  {
    id: "gl-draw-vertex-inner",
    type: "circle",
    filter: ["all", ["==", "$type", "Point"], ["==", "meta", "vertex"], ["!=", "mode", "simple_select"]],
    paint: { "circle-radius": ["case", ["==", ["get", "active"], "true"], 5, 3], "circle-color": ACTIVE_ORANGE },
  },
  {
    id: "gl-draw-midpoint",
    type: "circle",
    filter: ["all", ["==", "meta", "midpoint"]],
    paint: { "circle-radius": 3, "circle-color": ACTIVE_ORANGE },
  },
];

// Draws/edits a Property boundary on the existing MapLibre map architecture
// (docs/adr/0004-property-boundary.md) using @mapbox/mapbox-gl-draw, which
// MapLibre's own documentation lists as directly compatible - not a second
// mapping system. onSave receives the drawn polygon's raw GeoJSON geometry;
// the caller (a server action) is responsible for persisting it.
export default function PropertyBoundaryMap({
  existingBoundary,
  onSave,
}: {
  existingBoundary: FeatureCollection;
  onSave: (geometry: Geometry) => Promise<{ error?: string }>;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const drawRef = useRef<MapboxDraw | null>(null);
  const [hasShape, setHasShape] = useState(existingBoundary.features.length > 0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    configureMaplibreWorker();
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: baseStyle("aerial"),
      // Netherlands overview until a boundary is drawn or loaded.
      center: [5.3, 52.2],
      zoom: 7,
    });
    mapRef.current = map;
    map.addControl(new BasemapToggle("aerial"), "top-right");

    const draw = new MapboxDraw({
      displayControlsDefault: false,
      controls: { polygon: true, trash: true },
      styles: DRAW_STYLES,
    });
    drawRef.current = draw;
    map.addControl(draw as unknown as maplibregl.IControl, "top-left");

    // mapbox-gl-draw dispatches its own custom events ("draw.create" etc.)
    // through the map's underlying event emitter at runtime, but MapLibre's
    // own event-type map has no knowledge of them - cast to the emitter's
    // untyped surface rather than widening maplibregl.Map's public types.
    const untypedMap = map as unknown as {
      on(type: string, listener: () => void): void;
    };
    const syncHasShape = () => setHasShape(draw.getAll().features.length > 0);
    untypedMap.on("draw.create", syncHasShape);
    untypedMap.on("draw.update", syncHasShape);
    untypedMap.on("draw.delete", syncHasShape);

    map.on("load", () => {
      if (existingBoundary.features.length > 0) {
        draw.set(existingBoundary);
        const bounds = computeBounds(existingBoundary);
        if (bounds) map.fitBounds(bounds, { padding: 40, animate: false });
      }
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
    // existingBoundary is only used to seed the initial draw state - refetching
    // it on every keystroke of an unrelated parent re-render is not desired.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleSave() {
    const draw = drawRef.current;
    if (!draw) return;
    const all = draw.getAll();
    if (all.features.length === 0) {
      setError("Draw a boundary before saving.");
      return;
    }
    setSaving(true);
    setError(null);
    const result = await onSave(all.features[0].geometry as Geometry);
    setSaving(false);
    if (result.error) {
      setError(result.error);
    }
  }

  return (
    <div>
      <div ref={containerRef} className="h-96 w-full rounded-md border border-gray-200" />
      <div className="mt-2 flex items-center gap-3">
        <button
          type="button"
          onClick={handleSave}
          disabled={saving || !hasShape}
          className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {saving ? "Saving..." : "Save boundary"}
        </button>
        <p className="text-xs text-gray-500">
          Use the polygon tool (top-left) to draw or edit, then Save. The trash tool clears the
          current shape.
        </p>
      </div>
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
    </div>
  );
}
