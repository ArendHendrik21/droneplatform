# FLIGHT_DATA_SPEC.md

## 1. Purpose

This document defines how drone flight data is ingested, preserved, normalized, validated, analyzed and exposed to the rest of the platform.

The central design requirement is:

> Multiple drone manufacturers and export formats must feed one consistent internal flight model without losing source-specific information or provenance.

---

## 2. Initial Sources

Initial parser targets:

- DJI KML
- DJI KMZ where applicable
- XAG KML/KMZ where available
- DJI Excel ("Team Task Data Report") as an **enrichment** source (§2a) - never a standalone flight source

The platform must be designed so additional manufacturers/formats can be added through adapters.

```text
DJI adapter ----XAG adapter -----+--> Normalized Flight
Future adapter --/
```

### 2a. Primary vs. enrichment sources (decision)

Not every source defines a new Flight. A source file has exactly one of two roles:

- **Primary**: defines a Flight's geometry and timing. Today: DJI/XAG KML/KMZ. A primary file resolves to at most one Flight.
- **Enrichment**: adds fields to an *existing* Flight without redefining it - never touches geometry, coverage, or timing that a primary source already established. Today: the DJI SmartFarm/AGMS Excel export (sheet `flight record`; see docs/research/dji-agras-bronformaten.md §3), which carries fields the KML never contains at all (pilot name, battery serial number) but no route/geometry. An enrichment file may describe **multiple** flights in one file (one row per flight) and so may resolve to multiple Flights, one per row.

`flight_source_links` (docs/adr/0002-multi-source-flight-and-xlsx-enrichment.md) is the record of every source-file-to-Flight relationship, replacing an earlier one-file-per-Flight assumption. A Flight is never defined by more than one primary source, but may be enriched by any number of enrichment sources over time.

### 2b. Matching an enrichment row to a Flight (decision)

Matching is deterministic and automatic-only when unambiguous: an enrichment row's parsed time window is compared against candidate Flights' `started_at`/`ended_at` in the same Job (60-second tolerance). Exactly one candidate → automatic match. Zero or more than one candidate → the row is left `unmatched`/`ambiguous` and **nothing is merged** - matching must never guess. An operator can resolve an ambiguous/unmatched row manually (`POST /flights/source-files/{id}/rows/{row}/attach`). See the ADR for the full algorithm and why aircraft-nickname matching was considered and rejected as a refinement signal (no KML-side field is proven to carry the same value).

---

## 3. Source File Preservation

Every uploaded flight source is preserved unchanged.

Required metadata should include:

- file ID
- original filename
- MIME/content type
- file size
- SHA-256 checksum
- upload timestamp
- uploader
- organization
- job
- source/manufacturer if known
- parser version
- processing status

The raw source is immutable from the application's normal workflow.

---

## 4. Processing States

Each attempt to process a flight source file is tracked as a distinct **ProcessingRun** record with `task_type = "flight_parse"` (ARCHITECTURE.md §17), not as the business **Job**. A single `FlightSourceFile` has one-to-many `ProcessingRun`s over its lifetime — one per upload attempt and per reprocessing attempt (§17).

The states below are the `task_type = "flight_parse"` stage machine — a finer-grained view specific to flight processing, stored as `ProcessingRun.stage`. They map onto the generic `ProcessingRun.status` from ARCHITECTURE.md §17 as follows: `UPLOADED` through `ANALYZING` all correspond to `status = RUNNING`; `READY` corresponds to `status = SUCCEEDED`; any `*_FAILED` stage corresponds to `status = FAILED`. Other task types (report generation, bulk import) do not use this stage machine — they use `status` alone, optionally with their own `stage` values.

A flight ProcessingRun should move through explicit stages:

```text
UPLOADED
  |
  v
VALIDATING
  |
  v
IDENTIFIED
  |
  v
PARSING
  |
  v
NORMALIZING
  |
  v
VALIDATING_DATA
  |
  v
ANALYZING
  |
  v
READY
```

Failure states must preserve the source:

```text
VALIDATION_FAILED
PARSE_FAILED
NORMALIZATION_FAILED
ANALYSIS_FAILED
```

A failed source can be reprocessed with a newer parser version, which creates a new ProcessingRun against the same `FlightSourceFile` (§17) — the source file is never re-uploaded to retry.

---

## 5. Parser Architecture

Each source adapter should expose a consistent interface.

Conceptually:

```text
FlightParser
├── detect()
├── validate()
├── parse()
└── normalize()
```

A parser should not directly modify unrelated business records.

It produces structured flight data and validation/provenance information.

---

## 6. KML/KMZ Handling

KML is XML and therefore untrusted input.

Processing must:
- use secure XML parsing
- limit file size
- protect against XML entity attacks
- validate expected structure
- handle malformed input gracefully

KMZ is a ZIP archive.

Processing must protect against:
- path traversal
- zip bombs
- excessive extracted size
- unexpected files
- malformed archives

The application must never execute files contained in a drone archive.

---

## 7. Normalized Flight Model

Every Flight has a `flight_type`, either `reconnaissance` or `application` (see PROJECT_SPEC.md §3, §9, §11). This is set at import time — from the source where a source distinguishes survey/mapping tasks from spray/spread tasks, otherwise from operator input — and determines which parts of the model below are expected to be populated:

- `application` flights are expected to carry `application` and `coverage` data (§12, §13). Their absence is a data-quality warning (§14).
- `reconnaissance` flights are not expected to carry `application` or `coverage` data at all; its absence on a `reconnaissance` flight is not a data-quality warning. A `reconnaissance` flight instead produces derived imagery layers, tracked outside this normalized model (see PROJECT_SPEC.md §12a) and linked back to the Flight as their source.

The normalized model should contain, where available:

```text
Flight
├── identity
│   ├── id
│   ├── source_file_id
│   ├── source_type
│   └── source_version
│
├── flight_type (reconnaissance | application)
│
├── ownership
│   ├── organization_id
│   ├── job_id
│   └── operator_id
│
├── aircraft
│   ├── manufacturer
│   ├── model
│   └── identifier where legally/technically appropriate
│
├── pilot_name (source-reported, personal data - §7a)
│
├── timing
│   ├── started_at
│   ├── ended_at
│   └── duration
│
├── geometry
│   ├── route
│   ├── points where available
│   ├── field boundary
│   └── coverage                      (application flights only)
│
├── task
│   ├── task type
│   ├── task metadata
│   └── source-specific metadata
│
├── application                        (application flights only - §13; see also
│                                        PROJECT_SPEC.md §13a for the separate,
│                                        job-level legal treatment record)
│   ├── product
│   ├── dosage
│   ├── volume
│   ├── flow
│   └── other measurements
│
├── quality
│   ├── completeness
│   ├── warnings
│   └── unsupported data
│
└── provenance
```

Not all fields are mandatory.

### Decision: point-level telemetry storage (`flight_track_points`)

"points where available" above is satisfied by a dedicated `flight_track_points` table (one row per verified as-flown observation: position, altitude where the source provided it, and a real recorded timestamp), not by adding a Z/M dimension to `route_geometry` — see `docs/adr/0001-flight-track-point-telemetry-preservation.md` for the full reasoning and alternatives considered. It is populated only from a source `gx:Track` (or equivalent verified per-point telemetry structure) — never from a plain, untimed route line, which cannot supply a genuine per-point timestamp. This table is purely additive: it does not change `route_geometry`, the map, or the coverage calculation, and today nothing reads it back (no API endpoint or map layer yet) - it exists to stop discarding a real source observation, not to introduce a telemetry feature ahead of a concrete product need.

### Decision: aircraft identity across flights

A job can hold flights from several aircraft. An aircraft is identified by `aircraft.manufacturer` plus `aircraft.identifier` (the hardware serial: DJI KML `Flight Controller ID`, XAG `serial number`) - never by the operator's nickname (DJI `Aircraft Name`, XAG `aircraft name`), which is kept in `source_specific_data` and used only as a label, and never by the DJI cloud API's per-session `serial_number`. A flight without an identifier is not assigned to any aircraft. Grouping, per-aircraft figures and overlapping flights of different aircraft: docs/adr/0018-multi-aircraft-jobs.md.

### Decision: source-reported pilot identity (`pilot_name`)

A source may report the pilot/operator's name (e.g. the DJI Excel `Pliot Name` column - DJI's own typo, not corrected on read). This is **personal data**, distinct from any internal application user (`ownership.operator_id` above refers to an authenticated platform user; nothing here conflates the two). It is stored on the normalized Flight, with full provenance, and is visible through the internal/operator-facing flight detail API only - never through the customer-facing structured export (§20) unless a future product requirement explicitly adds it there. See SECURITY.md §22 for its GDPR/retention treatment and docs/adr/0002-multi-source-flight-and-xlsx-enrichment.md decision 5 for the full reasoning.

---

## 8. Source Data vs Derived Data

Every field must be classified as one of:

- SOURCE
- CALCULATED
- INFERRED
- USER_ENTERED
- EXTERNAL_REFERENCE

The UI/reporting layer must be able to distinguish these.

Example:

```text
Field area
source: user-entered
value: 6.8 ha

Covered area
source: calculated
method: flight geometry intersection
algorithm_version: 1
value: 6.66 ha
```

---

## 9. Units

Internally, measurements must use explicit canonical units.

Examples:

- area: square metres internally, hectares for presentation where appropriate
- distance: metres
- altitude: metres
- speed: metres/second
- volume: litres
- dosage: explicit unit rather than a bare number
- duration: seconds internally

Every conversion must be explicit and tested.

Never store a number without knowing its unit.

---

## 10. Coordinate Reference Systems

Raw coordinates must retain their source CRS/reference assumptions where known.

Geospatial calculations must use an appropriate CRS.

The system must not calculate area/distance by blindly treating latitude/longitude degrees as metres.

Persist:
- source CRS where known
- calculation CRS where relevant
- transformation/projection method

### Decision: storage CRS, calculation CRS and geometry type

- Geometry columns use the PostGIS `geometry` type (not `geography`) — see ARCHITECTURE.md §15 for the rationale.
- Geometries are stored as received, in WGS84 (EPSG:4326), since that is the native CRS of KML/GPS sources. Parsers must not silently reproject on ingest.
- Any calculation that needs planar accuracy (area, distance, buffers, coverage) first transforms the relevant geometry into a projected metric CRS selected per job: the UTM zone matching the field's centroid longitude (EPSG:326xx for northern hemisphere, EPSG:327xx for southern). This is computed automatically from the geometry, not configured manually per job.
- The selected calculation CRS (EPSG code) is recorded in the resulting value's provenance record (§15) as `calculation_crs`, so results are reproducible.

---

## 11. Route Geometry

The normalized flight should expose the actual available route geometry.

Possible representations:
- LineString/MultiLineString
- ordered point/telemetry records where available

The system must preserve source ordering where meaningful ("ordered point/telemetry records" is `flight_track_points`, §7).

Route geometry must not be interpreted as application coverage automatically.

### Open question: planned route vs. actual flight track

`route_geometry` currently combines every line-shaped element found in the source (a planned/pre-mission route and an as-flown `gx:Track` alike) into one geometry, with no field-level distinction between them. This was assessed and deliberately left unchanged (`docs/adr/0001-flight-track-point-telemetry-preservation.md`): the only reliable per-element signal available is whether it carries a genuine per-point timestamp (a `gx:Track` does; a plain `<LineString>` may be a planned route, or may just be an untimed export with no way to tell), and the two fixtures examined so far are not enough evidence to design the right split without risking an invented distinction the source data doesn't actually support. Revisit once real operator source files are available.

---

## 12. Coverage

Coverage applies to `application` flights only (§7). It is a calculated concept unless the source explicitly provides authoritative coverage geometry. `reconnaissance` flights do not produce coverage; a missing coverage result on a `reconnaissance` flight is expected, not a quality warning (§14).

The calculation must define:
- source geometry
- field geometry
- buffer/width assumptions if any
- overlap treatment
- CRS
- algorithm version

Example:

```text
CoverageResult
├── field_area
├── calculated_covered_area
├── coverage_percentage
├── uncovered_area
├── methodology
└── algorithm_version
```

If required assumptions are unavailable, the system should report that coverage cannot be reliably calculated rather than inventing them.

---

## 13. Application Data

Application information must only be shown when actually supported by the source, and applies to `application` flights only (§7).

Possible values:
- product
- application rate
- dosage
- flow
- volume
- tank information
- application area

The system must preserve source units and convert only with explicit rules.

A missing dosage must remain missing.

**This section describes what an individual flight's source file reports about the application it performed — it is not the legally required treatment record.** Most of the fields Commission Implementing Regulation (EU) 2023/564 requires (authorisation number, growth stage/BBCH, parcel reference, start time as a regulatory record rather than a telemetry timestamp) never appear in a drone export at all; they are entered at the job level or inherited from job/customer/property data. That job-level record is `Application`, defined in PROJECT_SPEC.md §13a, and it is a separate object from the per-flight data described here — a flight may contribute some of its fields (e.g. measured volume) as one provenance source among several.

---

## 14. Flight Quality

The normalized flight should have a data-quality summary.

Possible warnings:

- route missing
- timestamps missing
- field boundary missing
- application data unavailable (application flights only — §7, §13)
- unsupported source element
- invalid coordinate
- incomplete telemetry
- conflicting metadata
- low-confidence inferred value

Quality warnings should not automatically invalidate a flight unless a minimum required field is absent. Absence of application/coverage data on a `reconnaissance` flight is never a warning (§7, §12, §13).

---

## 15. Provenance Model

This is the **canonical provenance schema** for the entire platform, referenced from ARCHITECTURE.md §14. There is exactly one provenance structure; it is not redefined elsewhere. It applies to any important derived, imported or user-entered value — flight data and beyond (e.g. quote line items, compliance results, the PROJECT_SPEC.md §13a Application record).

Conceptual structure:

```text
Provenance
├── source_file_id        (nullable — null when there is no backing file, e.g. USER_ENTERED)
├── source_format          (e.g. "DJI_KML", "XAG_KML", "user_input"; nullable)
├── source_field            (path/name of the field in the source, where applicable)
├── source_value             (raw value as found in the source, where applicable)
├── source_unit               (unit of source_value, where applicable)
├── normalized_value          (the value actually stored and used, ALWAYS in canonical
│                              internal units per §9 — never a presentation unit)
├── normalized_unit            (canonical internal unit per §9, e.g. "m2", "s", "m/s")
├── derivation_type             (SOURCE | CALCULATED | INFERRED | USER_ENTERED |
│                                EXTERNAL_REFERENCE — see §8)
├── calculation_method          (required if derivation_type is CALCULATED or INFERRED)
├── calculation_version          (required if derivation_type is CALCULATED or INFERRED)
├── calculation_crs               (required if the calculation was geometry-based; §10)
├── parser_version                  (parser/software version that produced this row)
└── created_at
```

`normalized_value`/`normalized_unit` must always be canonical internal units (§9). Presentation units (e.g. hectares, formatted dates) are derived at render time from the normalized value and are never written back into a provenance record.

This allows the system to answer:

> Where did this number come from?

---

## 16. Source-Specific Extensions

The normalized model must not erase manufacturer-specific data.

Use a controlled extension area for source-specific metadata.

For example:

```text
normalized common data
+
source_specific_data
```

Source-specific fields should be namespaced by manufacturer/format.

This prevents the common model from becoming polluted with every vendor's proprietary field.

---

## 17. Reprocessing

A source file may be processed again using a newer parser. This creates a new **ProcessingRun** (§4; ARCHITECTURE.md §17) linked to the same, unchanged `FlightSourceFile` — reprocessing never creates a new source-file record.

The original source remains unchanged.

Each ProcessingRun must record the full field set defined in ARCHITECTURE.md §17 (`task_type`, `status`, `attempt`/`max_attempts`, `error`, timestamps, etc.), and for `task_type = "flight_parse"` specifically:
- parser version
- current stage (§4)
- errors/warnings
- resulting normalized dataset version

The currently displayed normalized flight is always produced by exactly one ProcessingRun; the system must be able to identify which one, and list prior ProcessingRuns for the same source file.

---

## 18. Idempotency

Uploading the exact same source file twice should not create unexplained duplicate flight records.

The SHA-256 checksum is used to detect identical files. Duplicate handling is scoped **per Job**, since a Job is the ownership/isolation boundary for source files, not the organization as a whole.

### Decision: duplicate upload rule

- **Same checksum uploaded again to the same Job:** the upload is rejected by default. The API returns a reference to the existing `FlightSourceFile` and the status of its latest `ProcessingRun`, instead of silently creating a duplicate. The operator may explicitly choose "reprocess" (creates a new ProcessingRun against the existing file, §17) or "force re-upload" (creates a new, separate `FlightSourceFile` with an explicit `duplicate_of_file_id` reference) if they genuinely intend to re-submit.
- **Same checksum uploaded to a different Job (same organization):** the upload is allowed — this is a legitimate scenario (e.g. the same physical log intentionally attached to a related job) — but the API surfaces a non-blocking warning identifying the other Job(s) that already reference an identical file, and the relationship is recorded for audit purposes (§21 ARCHITECTURE.md).
- **Same checksum across different organizations:** not treated as a duplicate at all; tenant isolation applies as normal, and organizations must not learn of each other's files via checksum collision (SECURITY.md §5).
- Reprocessing an existing `FlightSourceFile` with a newer parser version always creates a new `ProcessingRun`; it never creates a new `FlightSourceFile` (§17).
- Reprocessing an **enrichment** source file (§2a) recomputes matching for every row **except** a row already resolved manually (`match_method = "manual"`) - a manual operator decision is never silently overridden by an automatic reprocess (docs/adr/0002-multi-source-flight-and-xlsx-enrichment.md decision 2).

---

## 19. Testing Fixtures

Real/demo source files should be stored in the test fixture repository when licensing and distribution rights permit.

Example:

```text
tests/
└── fixtures/
    ├── dji/
    │   ├── example_01.kml
    │   └── example_02.kmz
    └── xag/
        └── example_01.kml
```

Tests should verify:
- parser detection
- successful parsing
- normalized fields
- units
- CRS
- geometry
- expected warnings
- regression behavior

---

## 20. Customer Output Rules

Customer-facing output should use normalized/validated data.

A report must not read arbitrary raw XML/KML fields directly.

Customer output should clearly identify unavailable information.

For example:

```text
Application rate: Not available in uploaded flight data
```

rather than:

```text
Application rate: 0
```

---

## 21. Future Integrations

The architecture should support future direct integrations such as:
- DJI platform/account APIs where legally and technically available
- XAG integrations
- other manufacturers
- cloud synchronization
- operator fleet systems

These should use adapters/connectors rather than changing the normalized domain model for each integration.

---

## 22. Data Contract Stability

Changes to the normalized flight model are significant.

Changes require:
- migration where applicable
- updated schemas
- updated parser tests
- updated fixture tests
- consideration of report compatibility
- documented change where customer-visible

The normalized model is a core platform contract.