# 0004: Property as a first-class geographic domain with versioned boundaries

## Context

PROJECT_SPEC.md §3, §5, §12 and ARCHITECTURE.md §12, §15 treat a Property's
boundary as core, reusable geographic data — not an optional attribute bolted
onto a name/address record. The Customer/Property/Job milestone requires
resolving several concrete questions the specification does not answer in
exact schema terms:

1. What does a Property boundary represent — the physical/legal parcel, a
   Job's operational area, or both?
2. Polygon, MultiPolygon, or something else?
3. How is a boundary initially created — drawn, imported, derived from a
   flight, or a combination?
4. Should it be versioned so historical Jobs/reports aren't silently changed
   by a later edit?
5. How is boundary provenance represented, consistent with the existing
   provenance architecture (FLIGHT_DATA_SPEC.md §15)?
6. How does a Property boundary relate to a Job when the Job covers only
   part of the Property?

The existing schema (migration 0003) already made a partial, incorrect-in-
hindsight decision: a plain `properties.boundary MULTIPOLYGON` column, never
written or read by any code. This ADR replaces it before any real data
depends on it.

## Decision

### 1. Property boundary vs. Job/Flight boundary — distinct concepts

`Property.boundary` (now `PropertyBoundary`, see below) represents the
physical/legal parcel: an organization-owned, persistent geographic identity
that outlives any one Job (PROJECT_SPEC.md §5: "the same property may be
referenced by jobs for different customers over time"; ARCHITECTURE.md §12).

This is already distinct, in the existing implementation, from
`Flight.field_boundary_geometry` — the boundary a specific flight's *source
file* reported for that flight (FLIGHT_DATA_SPEC.md §7), which may cover only
part of the Property (leased subsets, phased spraying, a partial job) or use
a slightly different digitization than the Property's own registered
boundary. These are not merged into one field: a Property's boundary is the
operator's own authoritative record of the parcel; a Flight's boundary is
whatever a specific drone source file measured for one flight. Nothing about
this milestone requires reconciling the two (e.g. "does this flight's
reported boundary match the Property's boundary?") — that is squarely a
future coverage/compliance question (PROJECT_SPEC.md §13, §7), deferred until
those domains exist and can specify what "reconciling" should mean.

A Job does **not** get its own third, separate boundary field in this
milestone. PROJECT_SPEC.md §5 lists "field boundary" as one of several things
a Job *may capture where available* at creation time, not a schema
requirement distinct from Property/Flight. Today that's satisfied by the
Job's Property boundary (persistent) and its Flights' own boundaries
(as-flown-per-source) — adding a redundant Job-level boundary with no
consumer yet would be speculative (ARCHITECTURE.md §29 rule 18). If a future
requirement needs "just this portion of the property for this job," that's
better modeled as an explicit job-scoped sub-boundary once pre-flight
intelligence or compliance actually need to reason about it.

### 2. Geometry type: MultiPolygon

Matches every other boundary/coverage geometry in the schema
(`Flight.field_boundary_geometry`, `Flight.coverage_geometry`) and real
parcels are frequently non-contiguous (a "field" split by a ditch, road, or
non-farmable strip) — a plain `Polygon` would force an artificial single-ring
simplification. `MultiPolygon` is a strict superset and the existing map/
GeoJSON pipeline already handles it (`extractPositions`/`buildLayerSpecs` in
`frontend/src/lib/`).

### 3. Boundary versioning — new row per edit, never mutate

A `property_boundaries` table holds one immutable row per boundary version.
Editing a boundary inserts a new row and sets `superseded_at` on the previous
current one; "current" is `superseded_at IS NULL`, enforced unique per
`property_id` by a partial unique index. `Property` itself carries no
boundary/pointer column.

This directly answers question 4 (do not silently change historical
Jobs/reports) and mirrors a pattern this codebase already committed to for
exactly the same reason: `ProcessingRun`/`Flight` reprocessing never mutates
a prior result in place, it creates a new attempt with its own
`result_dataset_version` (ARCHITECTURE.md §17). Retrofitting versioning after
real boundaries exist and are already referenced by reports/calculations
would require a migration that guesses at historical intent; doing it now
costs one extra table and no behavior change for the operator.

### 4. Boundary creation mechanisms — draw, GeoJSON import, derive from flight

All three are implemented, since each is a well-defined, non-speculative
capture path already implied by the existing requirements:

- **Drawn on the map** (`source_type = drawn`): the primary, day-to-day path.
  Implemented on the existing MapLibre map architecture (no second mapping
  system) using `@mapbox/mapbox-gl-draw`, which MapLibre's own documentation
  lists as directly compatible (see the frontend report section for the
  dependency evaluation).
- **Imported GeoJSON** (`source_type = imported`): an operator pastes/uploads
  a GeoJSON `Polygon`/`MultiPolygon`. Deliberately scoped to GeoJSON, not
  KML — GeoJSON maps directly and unambiguously onto the stored geometry with
  no format-specific parsing decisions to invent. KML import is not built:
  unlike a drone flight log, a general KML document has no established
  "which geometry is the boundary" convention the way FLIGHT_DATA_SPEC.md
  defines for DJI/XAG sources, so building it now would mean inventing that
  convention rather than reading an existing one.
- **Derived from a flight** (`source_type = derived_from_flight`,
  `source_flight_id` set): copies a specific Flight's own
  `field_boundary_geometry` into a new Property boundary version. Directly
  supported by data that already exists (no invented semantics) and directly
  serves the Property↔Flight association the milestone calls out.

### 5. Boundary provenance

`PropertyBoundary` carries the same *concepts* FLIGHT_DATA_SPEC.md §15
defines — source/derivation, calculation method, calculation version,
calculation CRS — as inline columns (`source_type`, `source_flight_id`,
`area_m2`, `calculation_method`, `calculation_version`, `calculation_crs`),
not as rows in `FlightValueProvenance`. That table's shape (many rows, one
per independently-provenanced scalar field, all tied to a `flight_id`) fits
a Flight's many fields; a Property boundary version is a single geometry
value plus its one derived scalar (`area_m2`) per version, so a second
differently-shaped multi-row table would be pure overhead for no benefit.
This is "extend the canonical schema" in spirit — same vocabulary, same
answerable questions ("where did this come from," "was it calculated," "by
which method/version/CRS") — not a second, competing provenance structure
(ARCHITECTURE.md §14 explicitly permits reuse of the concept without forcing
literal reuse of a table shape that doesn't fit).

`area_m2` is always `CALCULATED` (never a raw source value) using the same
UTM-zone-from-centroid CRS selection already used for flight coverage
(`app.geospatial.crs.project_for_calculation`, ARCHITECTURE.md §15).

### 6. Job ↔ Property relationship

Unchanged from the existing decision (migration 0003, ARCHITECTURE.md §12):
`Job.property_id` references one Property; a Property may be referenced by
many Jobs, for different Customers, over time. `Job` does not reference a
specific `PropertyBoundary` version — it always reflects whichever boundary
is current at read time, which is correct for "what is this parcel today,"
the only use this milestone needs. Pinning a Job/report to a specific
boundary version is deferred until a concrete consumer (a coverage
comparison, a generated report) needs a frozen-in-time reference — that
consumer, when built, uses `PropertyBoundary.id` directly, which already
exists and is immutable.

## Alternatives considered

- **Boundary as a plain mutable column on `Property`** (the pre-existing
  0003 decision): simplest, but silently rewrites history on every edit —
  exactly what question 4 asks to avoid, and exactly the failure mode
  ARCHITECTURE.md §2.3/§2.4 exists to prevent for derived/imported values.
  Rejected.
- **A generic polymorphic provenance table** (`entity_type` + `entity_id` +
  the canonical provenance columns), refactoring `FlightValueProvenance` to
  be reusable across domains: would satisfy "one provenance shape" more
  literally, but requires migrating existing flight provenance data/queries
  for a benefit this milestone doesn't need (a boundary has one derived value,
  not many), and is exactly the kind of unrelated refactor TESTING.md §22
  and ARCHITECTURE.md §29 rule 17 warn against mid-feature. Deferred until a
  second domain genuinely needs many independently-provenanced fields the
  way Flight does.
- **KML import for boundaries**: rejected for this milestone — no
  established "which element is the boundary" convention exists for a
  general KML document the way FLIGHT_DATA_SPEC.md establishes for DJI/XAG
  flight sources; building it now would mean inventing that convention.

## Consequences

- `properties.boundary` (migration 0003) is dropped; nothing depended on it.
- Every future consumer of "the current boundary" reads
  `property_boundaries WHERE property_id = :id AND superseded_at IS NULL`
  (or the dedicated service helper), never a column on `Property`.
- A future coverage/compliance feature that wants to compare a Flight against
  the Property boundary that was current *at flight time* can do so, because
  every historical version remains queryable and immutable.

## Addendum (2026-11-22): boundary from BRP Gewaspercelen

`POST /properties/{id}/boundary/from-brp` takes the boundary from the Dutch
crop-parcel register (BRP Gewaspercelen, RVO via PDOK, public domain): the
smallest registered parcel containing a given point, landscape elements
skipped (`app/properties/brp.py`). It is an ordinary `imported` version;
migration 0013 adds `property_boundaries.source_reference`, which records
the register, edition, crop and the register's own feature id, so the
version stays traceable after next year's register replaces it
(ARCHITECTURE.md §22). No new `source_type`: the distinction that matters
for versioning is drawn/imported/derived, and the reference says from
where. BRP carries no official parcel identifier, so
`Property.parcel_reference` is not filled from it. The live PDOK call is
not exercised by the test suite (canned responses in the verified shape);
check it once against the real service.
