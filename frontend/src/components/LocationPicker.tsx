"use client";

import { useEffect, useRef } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { FeatureCollection } from "geojson";
import { computeBounds } from "@/lib/mapBounds";
import { SOURCE_ID, buildLayerSpecs } from "@/lib/mapLayers";
import { BasemapToggle, baseStyle } from "@/lib/basemap";
import { configureMaplibreWorker } from "@/lib/maplibreWorker";

// A map to pick one spot: click to place the marker. The context layers
// (parcel boundary, earlier observations) are drawn for orientation only.
export default function LocationPicker({
  context,
  value,
  onPick,
}: {
  context: FeatureCollection;
  value: [number, number] | null;
  onPick: (lngLat: [number, number]) => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markerRef = useRef<maplibregl.Marker | null>(null);
  const onPickRef = useRef(onPick);

  useEffect(() => {
    onPickRef.current = onPick;
  }, [onPick]);

  // Created once; new context data (e.g. an observation just saved) is
  // swapped in, so the map does not reset while the operator is using it.
  const contextRef = useRef(context);
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    configureMaplibreWorker();
    // Open on the parcel straight away: a click before a later fit would
    // put the spot somewhere else entirely.
    const bounds = computeBounds(contextRef.current);
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: baseStyle("aerial"),
      ...(bounds
        ? { bounds, fitBoundsOptions: { padding: 40 } }
        : { center: [5.3, 52.2] as [number, number], zoom: 7 }),
    });
    mapRef.current = map;
    map.addControl(new BasemapToggle("aerial"), "top-right");
    map.getCanvas().style.cursor = "crosshair";
    map.on("load", () => {
      const initial = contextRef.current;
      map.addSource(SOURCE_ID, { type: "geojson", data: initial });
      for (const layer of buildLayerSpecs(initial)) map.addLayer(layer);
    });
    map.on("click", (event) => onPickRef.current([event.lngLat.lng, event.lngLat.lat]));
    const observer = new ResizeObserver(() => map.resize());
    observer.observe(containerRef.current);
    return () => {
      observer.disconnect();
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    contextRef.current = context;
    const map = mapRef.current;
    const source = map?.getSource(SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (!map || !source) return;
    source.setData(context);
    for (const layer of buildLayerSpecs(context)) {
      if (!map.getLayer(layer.id)) map.addLayer(layer);
    }
  }, [context]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!value) {
      markerRef.current?.remove();
      markerRef.current = null;
      return;
    }
    if (!markerRef.current) {
      markerRef.current = new maplibregl.Marker({ color: "#1d2420" }).setLngLat(value).addTo(map);
    } else {
      markerRef.current.setLngLat(value);
    }
  }, [value]);

  return <div ref={containerRef} className="h-72 w-full border border-rule" />;
}
