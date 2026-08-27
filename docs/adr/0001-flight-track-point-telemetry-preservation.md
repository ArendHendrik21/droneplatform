# 0001: Flight track point telemetry preservation

## Context

A focused data-model review (following the flight-visualization vertical slice) found that the DJI parser was silently discarding altitude: every coordinate in both the DJI and XAG test fixtures includes altitude (`lon,lat,alt`), but `parse_coordinates()` only ever read the first two components. Per-point timestamps fared similarly - `extract_track_timestamps()` collected every `<when>` value only to reduce them to `min`/`max` (`started_at`/`ended_at`), discarding the individual observations.

`ARCHITECTURE.md` §2.3 ("Source data is authoritative") and §9 ("Flight Data Architecture") both anticipate this: point-level telemetry may or may not be available per source, and the system must represent that distinction explicitly rather than lose it. Neither document mandated a specific storage shape for point-level telemetry when it *is* available - that was still an open decision.

Two source structures exist for line-shaped geometry in a KML flight log:
- `<gx:Track>`: `<when>`/`<gx:coord>` pairs - a genuine per-point observation (position + a real recorded time, altitude when present).
- a plain `<LineString>`: coordinates only, no per-point time - could be a planned/pre-mission route, or an untimed as-flown export; the source alone doesn't say which.

Today's DJI fixture has both, in separate Placemarks ("Planned Route" and "Flight Track"), merged today into a single `route_geometry` `MultiLineString` with no field-level distinction. The XAG fixture has only the second kind, and no `gx:Track` at all.

Neither fixture contains an explicit per-point speed value; speed is never being "lost" today - it would have to be *computed* from consecutive position/time deltas, which is a separate (calculated, not preservation) question.

Note also: the original uploaded file is preserved unchanged regardless (§2.3, §11), and can be reprocessed with a newer parser (§17 of this document). Nothing here was an irrecoverable data-loss or compliance problem - it was a normalized-model completeness gap.

## Decision

Add an additive `flight_track_points` table: one row per verified as-flown observation, populated **only** from `gx:Track` elements (the only structure that gives a real per-point timestamp).

```
flight_track_points
  id, organization_id, flight_id (FK, cascade)
  sequence_index      -- explicit order, not inferred from recorded_at
  recorded_at            timestamptz NOT NULL
  position                 geometry(Point, 4326)
  altitude_m                 numeric NULL   -- missing is not zero (ARCHITECTURE.md §2.4)
```

`route_geometry` is unchanged - both planned-route lines and `gx:Track` lines continue to feed it exactly as before, still used by the map and coverage calculation. This table is purely additive and does not touch any existing behavior, column, or test.

No new API endpoint or map layer is added in this change. The data is preserved; whether/how to surface it is a separate, later product decision.

The **planned-route-vs-actual-track split at the model level is explicitly deferred**, not decided. The only reliable per-element signal is timestamp presence, not manufacturer identity - and two synthetic fixtures are not enough evidence to design the right rule without risking an invented distinction (this project's stated instruction: do not invent fields the source data doesn't actually support). This will be revisited once real operator source files are available.

## Alternatives considered

**Add a Z/M dimension to `route_geometry` directly** (PostGIS natively supports 4D X/Y/Z/M geometries - the standard OGC mechanism for trajectory data). Rejected for two concrete reasons: (1) a PostGIS column with an enforced type/dimension (typmod) requires every row to have that exact shape - since many flights (XAG's fixture, any future 2D-only source) will never have altitude/time, the column's type constraint would have to be relaxed to accept mixed dimensionality, losing a database-enforced guarantee the column has today; (2) standard GeoJSON has no `M` dimension, and the map/API already serve GeoJSON - per-point time could not be exposed through that path without custom serialization anyway.

**Split `route_geometry` into `planned_route_geometry` / `actual_route_geometry` now.** Rejected for this change - see "explicitly deferred" above.

## Consequences

- One new table, one migration (`0006_flight_track_points`), RLS applied identically to every other organization-owned table.
- Parser change: `extract_track_points()` (new, in `kml_common.py`) pairs `<when>`/`<gx:coord>` by their respective order within the track, tolerating a count mismatch by truncating to the shorter list rather than guessing a pairing.
- Reprocessing (`FLIGHT_DATA_SPEC.md` §17) deletes and reinserts this flight's `flight_track_points` rows, the same pattern already used for `flight_value_provenance`.
- No per-point `FlightValueProvenance` rows: the table's own FK lineage to `flight_id` already establishes where it came from, the same way `ProcessingRun`/`FlightSourceFile` already do for the whole `Flight` row without per-field provenance duplicating that.
- `flight_track_points` will be empty for any flight whose source never contained a `gx:Track` (today: every XAG upload) - this is the correct, honest state, not a bug.
