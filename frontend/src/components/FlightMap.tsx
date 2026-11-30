"use client";

import { useEffect, useRef } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { FeatureCollection } from "geojson";
import { computeBounds } from "@/lib/mapBounds";
import { SOURCE_ID, buildLayerSpecs } from "@/lib/mapLayers";
import { BasemapToggle, baseStyle } from "@/lib/basemap";
import { configureMaplibreWorker } from "@/lib/maplibreWorker";

// The map only ever renders layers the API actually returned data for
// (ARCHITECTURE.md §16: "must not show unavailable data as if it exists").
export default function FlightMap({ geojson }: { geojson: FeatureCollection }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    configureMaplibreWorker();
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: baseStyle("aerial"),
      center: [0, 0],
      zoom: 2,
    });
    mapRef.current = map;
    map.addControl(new BasemapToggle("aerial"), "top-right");

    map.on("load", () => {
      map.addSource(SOURCE_ID, { type: "geojson", data: geojson });

      for (const layer of buildLayerSpecs(geojson)) {
        map.addLayer(layer);
      }

      const bounds = computeBounds(geojson);
      if (bounds) {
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
