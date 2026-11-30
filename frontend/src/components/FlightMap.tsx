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

    // The container can change width after the map is created (fonts
    // loading, a <details> opening, a window resize): keep the canvas in step.
    const observer = new ResizeObserver(() => map.resize());
    observer.observe(containerRef.current);

    return () => {
      observer.disconnect();
      map.remove();
      mapRef.current = null;
    };
  }, [geojson]);

  if (geojson.features.length === 0) {
    return (
      <div className="flex h-96 items-center justify-center border border-rule bg-stone-50 text-sm text-muted">
        No map data available for this flight yet.
      </div>
    );
  }

  return <div ref={containerRef} className="h-[28rem] w-full border border-rule" />;
}
