import { setWorkerUrl } from "maplibre-gl";

// See scripts/copy-maplibre-worker.mjs: MapLibre's worker must be served from
// /public, or GeoJSON layers never render once the library is bundled.
export const MAPLIBRE_WORKER_URL = "/maplibre/maplibre-gl-worker.mjs";

let configured = false;

export function configureMaplibreWorker(): void {
  if (configured || typeof window === "undefined") return;
  setWorkerUrl(MAPLIBRE_WORKER_URL);
  configured = true;
}
