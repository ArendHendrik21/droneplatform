// Minimal local declaration for @mapbox/mapbox-gl-draw, covering only the
// surface PropertyBoundaryMap.tsx uses. The published @types package
// (@types/mapbox__mapbox-gl-draw) transitively imports types from the
// "mapbox-gl" package, which this project deliberately does not depend on
// (MapLibre GL JS is the map engine, ARCHITECTURE.md §4/§16) - pulling it in
// only for types would be a confusing, unused second "mapbox-gl" dependency.
declare module "@mapbox/mapbox-gl-draw" {
  import type { Feature, FeatureCollection, Geometry } from "geojson";
  import type { IControl } from "maplibre-gl";

  interface MapboxDrawOptions {
    displayControlsDefault?: boolean;
    controls?: Partial<Record<"point" | "line_string" | "polygon" | "trash" | "combine_features" | "uncombine_features", boolean>>;
    // A MapLibre-compatible replacement for the library's bundled default
    // theme - see PropertyBoundaryMap.tsx's DRAW_STYLES comment for why a
    // custom styles array is required at all. Typed loosely (the real shape
    // is a MapLibre StyleSpecification layer array) since this project does
    // not depend on "mapbox-gl" for its types (see this file's module doc).
    styles?: unknown[];
  }

  export default class MapboxDraw implements IControl {
    constructor(options?: MapboxDrawOptions);
    onAdd: IControl["onAdd"];
    onRemove: IControl["onRemove"];
    getAll(): FeatureCollection<Geometry>;
    set(featureCollection: FeatureCollection<Geometry>): string[];
    add(feature: Feature<Geometry> | FeatureCollection<Geometry>): string[];
    deleteAll(): MapboxDraw;
  }
}
