// MapLibre GL JS 6 runs its tile/GeoJSON processing in a module Web Worker
// that it loads from `new URL("./maplibre-gl-worker.mjs", import.meta.url)`.
// Once the library is bundled by Next.js (Turbopack/webpack), import.meta.url
// no longer points at node_modules, so that worker never loads: raster tiles
// (decoded on the main thread) still show, but GeoJSON layers - routes,
// coverage, boundaries - silently never render.
//
// The fix: serve the worker and the shared chunk it imports from /public and
// point MapLibre at it (src/lib/maplibreWorker.ts). This copies both files
// from the installed maplibre-gl, so they always match the library version.
// Runs before `dev` and `build`; the copies are git-ignored.
import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const dist = join(dirname(require.resolve("maplibre-gl/package.json")), "dist");
const target = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "maplibre");
mkdirSync(target, { recursive: true });
for (const file of ["maplibre-gl-worker.mjs", "maplibre-gl-shared.mjs"]) {
  copyFileSync(join(dist, file), join(target, file));
}
console.log(`maplibre worker copied to ${target}`);
