import { describe, expect, it, vi } from "vitest";
import { AERIAL_LAYER_ID, NL_BOUNDS, OSM_LAYER_ID, baseStyle, setBasemap } from "./basemap";

describe("baseStyle", () => {
  it("puts the Dutch aerial photo over OpenStreetMap, limited to the Netherlands", () => {
    const style = baseStyle();
    const ids = style.layers.map((l) => l.id);
    expect(ids.indexOf(OSM_LAYER_ID)).toBeLessThan(ids.indexOf(AERIAL_LAYER_ID));
    const aerial = style.sources["basemap-aerial-nl"] as { bounds: number[]; attribution: string };
    expect(aerial.bounds).toEqual(NL_BOUNDS);
    expect(aerial.attribution).toMatch(/Beeldmateriaal/);
    expect((style.sources["basemap-osm"] as { attribution: string }).attribution).toMatch(/OpenStreetMap/);
  });

  it("hides the aerial photo for the street map", () => {
    const layer = baseStyle("streets").layers.find((l) => l.id === AERIAL_LAYER_ID) as {
      layout: { visibility: string };
    };
    expect(layer.layout.visibility).toBe("none");
  });
});

describe("setBasemap", () => {
  it("switches the aerial layer on and off", () => {
    const map = { getLayer: vi.fn(() => ({})), setLayoutProperty: vi.fn() };
    setBasemap(map as never, "streets");
    setBasemap(map as never, "aerial");
    expect(map.setLayoutProperty.mock.calls).toEqual([
      [AERIAL_LAYER_ID, "visibility", "none"],
      [AERIAL_LAYER_ID, "visibility", "visible"],
    ]);
  });
});
