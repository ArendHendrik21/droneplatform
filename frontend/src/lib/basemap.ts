import type { IControl, Map as MapLibreMap, StyleSpecification } from "maplibre-gl";

// Background maps under the flight and parcel layers. Without one the map is
// a grey canvas with lines on it - nothing to recognise a field by.
//
// - OpenStreetMap raster tiles everywhere (ODbL; attribution required). Their
//   tile usage policy allows light use like this; a production deployment
//   with real traffic should switch to a paid or self-hosted tile provider.
// - PDOK luchtfoto (Beeldmateriaal Nederland, CC-BY 4.0) on top of it, limited
//   to the Netherlands by the source bounds: outside it there are no tiles,
//   and OpenStreetMap shows through.

export const OSM_SOURCE_ID = "basemap-osm";
export const AERIAL_SOURCE_ID = "basemap-aerial-nl";
export const OSM_LAYER_ID = "basemap-osm";
export const AERIAL_LAYER_ID = "basemap-aerial-nl";

export const PDOK_AERIAL_TILES =
  "https://service.pdok.nl/hwh/luchtfotorgb/wmts/v1_0/Actueel_orthoHR/EPSG:3857/{z}/{x}/{y}.jpeg";
export const OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

// [west, south, east, north] - the Netherlands, generously.
export const NL_BOUNDS: [number, number, number, number] = [3.2, 50.7, 7.3, 53.7];

export type BasemapKind = "aerial" | "streets";

export function baseStyle(kind: BasemapKind = "aerial"): StyleSpecification {
  return {
    version: 8,
    sources: {
      [OSM_SOURCE_ID]: {
        type: "raster",
        tiles: [OSM_TILES],
        tileSize: 256,
        maxzoom: 19,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>-bijdragers',
      },
      [AERIAL_SOURCE_ID]: {
        type: "raster",
        tiles: [PDOK_AERIAL_TILES],
        tileSize: 256,
        bounds: NL_BOUNDS,
        maxzoom: 19,
        attribution: 'Luchtfoto © <a href="https://www.beeldmateriaal.nl">Beeldmateriaal Nederland</a> / PDOK',
      },
    },
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#f3f4f6" } },
      { id: OSM_LAYER_ID, type: "raster", source: OSM_SOURCE_ID },
      {
        id: AERIAL_LAYER_ID,
        type: "raster",
        source: AERIAL_SOURCE_ID,
        layout: { visibility: kind === "aerial" ? "visible" : "none" },
      },
    ],
  };
}

type VisibilityMap = Pick<MapLibreMap, "setLayoutProperty" | "getLayer">;

export function setBasemap(map: VisibilityMap, kind: BasemapKind): void {
  if (!map.getLayer(AERIAL_LAYER_ID)) return;
  map.setLayoutProperty(AERIAL_LAYER_ID, "visibility", kind === "aerial" ? "visible" : "none");
}

// A small button in the map corner: "Kaart" while the aerial photo shows,
// "Luchtfoto" while the street map shows.
export class BasemapToggle implements IControl {
  private container: HTMLDivElement | null = null;
  private kind: BasemapKind;

  constructor(initial: BasemapKind = "aerial") {
    this.kind = initial;
  }

  onAdd(map: MapLibreMap): HTMLElement {
    const container = document.createElement("div");
    container.className = "maplibregl-ctrl maplibregl-ctrl-group";
    const button = document.createElement("button");
    button.type = "button";
    button.style.width = "auto";
    button.style.padding = "0 8px";
    button.style.fontSize = "12px";
    const label = () => (this.kind === "aerial" ? "Kaart" : "Luchtfoto");
    button.textContent = label();
    button.title = "Wissel tussen luchtfoto en kaart";
    button.addEventListener("click", () => {
      this.kind = this.kind === "aerial" ? "streets" : "aerial";
      setBasemap(map, this.kind);
      button.textContent = label();
    });
    container.appendChild(button);
    this.container = container;
    return container;
  }

  onRemove(): void {
    this.container?.remove();
    this.container = null;
  }
}
