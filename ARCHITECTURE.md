# ARCHITECTURE.md

## 1. Purpose

This document defines the technical architecture for the drone operations management platform.

The platform is intended to become a production-grade SaaS application for agricultural drone operators. It must support the complete operational workflow from customer/job intake through pre-flight intelligence, flight-data ingestion, geospatial analysis, customer reporting, documents, quotations and invoicing.

The architecture is deliberately designed to avoid a fragile AI-generated prototype ("vibecoding"). AI coding agents may implement against this architecture, but may not silently replace its fundamental technology or architectural decisions.

---

## 2. Architectural Principles

### 2.1 Production first

The system must be designed for real customer data, multiple organizations, security, auditability, maintainability and future integrations.

### 2.2 Modular monolith

The initial product is a modular monolith, not a microservice architecture.

All business domains live in one backend application but have explicit module boundaries. A module must not reach into another module's internal implementation without going through a defined interface/service.

We will only split services when a concrete scaling, reliability or organizational reason exists.

### 2.3 Source data is authoritative

Original uploaded files are preserved unchanged.

Derived values must never be presented as if they were directly measured source values.

Every important derived or imported value must have provenance:
- source
- source field where applicable
- unit
- value
- whether it is source data or calculated
- calculation method/version where applicable

### 2.4 Missing data is not zero

If a source does not contain a value, the system must represent it as unavailable/null/unknown.

The system must never invent values to make a report look complete.

### 2.5 Server-side authorization

Security must never depend on frontend visibility.

Every protected request must be authorized server-side, including organization/tenant isolation.

### 2.6 Database changes are migrations

The production database must never be modified by deleting/recreating the database.

All schema changes use versioned migrations.

### 2.7 Tests are part of the product

New core functionality requires automated tests.

Real DJI/XAG demo files are regression fixtures for the flight-data pipeline.

### 2.8 Human/legal accountability

Compliance and legal information must be source-based and versioned. AI-generated text must never independently determine whether an operation is legally permitted.

This principle extends to observations (§7, PROJECT_SPEC.md §3a): a system-generated observation is a proposal, not a fact, until a user accepts it and is recorded as its signer. The system may measure and flag deviations; it must not independently diagnose a cause.

---

## 3. High-Level System

```text
                        USERS
                          |
                          v
                 +------------------+
                 | Next.js Frontend |
                 | TypeScript/React |
                 +--------+---------+
                          |
                       HTTPS/REST
                          |
                          v
                 +------------------+
                 | FastAPI Backend  |
                 | Modular Monolith |
                 +---+---+---+------+
                     |   |   |
          +----------+   |   +----------------+
          |              |                    |
          v              v                    v
   +-------------+ +------------+     +---------------+
   | PostgreSQL  | | Redis +    |     | Object        |
   | + PostGIS   | | Workers    |     | Storage       |
   +-------------+ +------------+     +---------------+
          |
          +--------------------+
          |
          v
     Geospatial data

External/managed infrastructure:
- Supabase: managed PostgreSQL, Auth and Storage
- Map tile/data provider: replaceable
- Imagery processing engine: self-hosted, replaceable (§10a)
- Future DJI/API integrations: replaceable adapters
```

---

## 4. Technology Stack

### Frontend

- Next.js 16.x
- TypeScript
- React
- Tailwind CSS
- MapLibre GL JS
- Node.js 22.x LTS (build/runtime)

### Backend

- Python 3.13.x — target production runtime. Code should avoid 3.13-incompatible patterns and avoid relying on anything known to be removed/changed in 3.14, so the future 3.13 → 3.14 upgrade stays low-risk.
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic

### Database

- PostgreSQL 18.x — target production major version. Do not target PostgreSQL 19 while it remains beta; revisit this pin once 19 reaches GA and via an ADR (§30), not silently.
- PostGIS 3.4+

### Geospatial processing

- Shapely
- pyproj
- PostGIS spatial functions

### Imagery processing

- Self-hosted, OpenDroneMap-family engine (ODM/NodeODM or the ODX/NodeODX fork — §10a; the specific fork is an ADR decision, not implied by this line)
- Runs as a Celery task via the engine's REST API, output written through the existing `StorageService` (§11)

### Background processing

- Redis 7.x
- Celery 5.x

Redis and Celery are part of the production architecture from the first commit, not a later upgrade path for a synchronous prototype. Long-running, resource-intensive, independently retryable, or otherwise request-unsuitable work (flight parsing, ZIP/KMZ extraction, geospatial/coverage calculation, imagery processing, report/PDF generation, bulk imports, external synchronization) always runs as a Celery task, never inline in the HTTP request handler — including in the first vertical slice (§17, §18). The initial deployment may run a single worker process; the code path does not change when more workers are added later.

### Authentication

- Supabase Auth initially
- OIDC-compatible design so the identity provider can be replaced later if required

### Storage

- Supabase Storage initially
- Accessed through an internal storage abstraction
- S3-compatible design

### Testing

- pytest
- Playwright

### Quality

- Ruff
- ESLint
- Prettier
- TypeScript type checking

### CI/CD

- GitHub
- GitHub Actions

### Versioning Policy

All framework/runtime versions above are pinned to major version only. Minor/patch versions float via lockfiles (`uv.lock`/`poetry.lock` for Python, `package-lock.json` for Node) and are advanced through routine dependency maintenance (see §18 Dependency Security), not through edits to this document. A major-version upgrade (e.g. Next.js 16 → 17, PostgreSQL 18 → 19, Python 3.13 → 3.14) is an architectural change and should be recorded as an ADR (§30), not adopted silently the moment it becomes available.

---

## 5. Frontend Architecture

The frontend is a Next.js application.

Primary responsibilities:
- user interface
- navigation
- forms
- dashboards
- interactive map
- document views
- upload interface
- customer/job views
- report preview

The frontend must not:
- connect directly to PostgreSQL
- contain secrets
- perform authorization decisions
- implement authoritative business rules that can be bypassed through the API

### Frontend/Supabase boundary

The frontend uses the Supabase Auth client SDK directly only for login, session refresh and obtaining the user's JWT. It does not use Supabase client SDKs to read/write business data. Every business-data request (customers, jobs, flights, documents, quotes, invoices) goes through the FastAPI backend, which independently validates the JWT (§19).

Session handling uses the current Supabase SSR approach for Next.js (the `@supabase/ssr` package): auth cookies are set/read via Next.js middleware and server components, so the session survives server-side rendering and route handlers without storing tokens in `localStorage`. The browser only ever holds the Supabase **publishable/anon** key; the **service-role** key must never be present in any file shipped to the browser (bundled JS, `NEXT_PUBLIC_*` env vars, or otherwise) and is only used, if at all, by trusted backend/administrative code paths outside normal request handling (§19).

The frontend may download files directly from object storage using short-lived signed URLs issued by the backend's `StorageService.create_signed_url()` (§11), but never receives long-lived credentials or a Storage service-role key.

Business logic — validation rules, calculations, authorization decisions, state transitions — lives in the backend/domain layer only. The frontend may perform ergonomic client-side checks (e.g. disabling a submit button, inline form hints) purely for user experience, but every such rule must be re-enforced server-side; the frontend must never be the only place a business-critical rule is implemented, and must never talk to PostgreSQL directly to implement one.

### Map

MapLibre GL JS is the map rendering engine.

Map layers should be independently controllable, for example:
- field/property
- flight route
- calculated coverage
- application data
- imagery/derived layers (orthomosaic, elevation model, index — §10a)
- observations, plotted at their location (§7)
- environmental layers
- legal/compliance zones

The map must adapt to available data. A layer must not be displayed as authoritative if its underlying data is unavailable.

---

## 6. Backend Architecture

FastAPI is the HTTP/API layer.

### Repository layout

The project is a single monorepo, matching the modular-monolith principle (§2.2): one repository, one place to review a cross-stack change, one CI pipeline.

```text
repo/
├── frontend/         # Next.js application
├── backend/          # FastAPI application + Celery workers (same codebase)
├── docs/
│   └── adr/
└── .github/
    └── workflows/
```

Celery workers run from the same `backend/` codebase and share its domain/business logic, but are started as a distinct process (`celery -A app.worker worker`) from the API process (`uvicorn app.main:app`) — logically separated, not a separate repository or microservice.

Suggested `backend/` structure:

```text
backend/
├── app/
│   ├── main.py
│   ├── worker.py         # Celery app entrypoint
│   ├── config/
│   ├── api/
│   ├── auth/
│   ├── organizations/
│   ├── users/
│   ├── customers/
│   ├── properties/
│   ├── jobs/
│   ├── quotes/
│   ├── invoices/
│   ├── documents/
│   ├── processing/       # ProcessingRun model/service, shared by all task types
│   ├── flights/
│   │   ├── ingestion/
│   │   ├── parsers/
│   │   │   ├── dji/
│   │   │   └── xag/
│   │   ├── normalization/
│   │   └── analysis/
│   ├── imagery/           # imagery/ProcessedLayer pipeline (§10a)
│   ├── observations/       # Observation domain (§7)
│   ├── geospatial/
│   ├── compliance/
│   ├── reports/
│   ├── notifications/
│   ├── audit/
│   └── shared/
└── tests/
```

The exact directory structure may evolve, but domain boundaries must remain explicit.

---

## 7. Domain Boundaries

Core domains:

### Organizations
Multi-tenant company/account boundary.

### Users
Users, roles and organization membership.

### Customers
Customer/company/person records.

### Properties
Fields, parcels and relevant geographic objects.

A property's boundary is versioned, not a single fixed geometry. `PropertyBoundary` is a distinct record from `Property`: geometry, `valid_from`, `valid_to`, source (drawn, imported from KML, imported from an official parcel registry), `created_by`. A geospatial analysis always references the boundary version in force on the flight date being analyzed (§12), never the current boundary — see PROJECT_SPEC.md §5 for the product-level rationale (an old flight recalculated against a newer boundary would silently change historical coverage figures already delivered in a report).

### Jobs
The central business object representing an operational assignment.

### Quotes
Commercial quotation information.

### Flights
Imported and normalized drone flight information. A flight has a `flight_type` — `reconnaissance` or `application` — which determines what data it is expected to carry; see FLIGHT_DATA_SPEC.md §7. Imagery produced by a reconnaissance flight is processed into derived layers (§10a), not stored as part of the normalized flight model itself.

### Observations
Findings tied to a location on a property, distinct from a flight or a report. An observation has a geometry, an origin (`system_proposed`, `operator_manual`, `derived_from_analysis`), a status (`proposed`, `accepted`, `amended`, `rejected`), and — once accepted — a signer. It may link to the derived imagery layer it was identified from (§10a) and to a follow-up flight/application that resulted from it. See PROJECT_SPEC.md §3a for the full field list and product rules.

A system-generated observation is created as `proposed` and does not carry legal/reporting weight until a user accepts it (§2.8). This domain has no direct source-file ingestion path of its own — it is populated either by a user, or by analysis logic running against flight/imagery data, but never presented to a customer without a human-accepted status.

### Documents
Uploaded and generated files.

### Invoices
Invoice data and generated invoice documents.

### Geospatial
Shared spatial calculations and GIS services.

### Compliance
Legal/regulatory/environmental information and checks.

### Reports
Customer-facing and internal reports. A report is one of two views generated from a job's data — an internal view and a customer view — and its delivery to a customer is itself a recorded, immutable event (§23; PROJECT_SPEC.md §15).

### Audit
Immutable/restricted history of important actions.

---

## 8. Core Business Flow

The intended high-level flow is:

```text
Customer
   |
   v
Job / Assignment
   |
   +--> Quote
   |
   +--> Pre-flight intelligence
   |
   +--> Compliance checks
   |
   v
Actual flight(s) — reconnaissance and/or application
   |
   v
Flight data upload/sync
   |
   v
Raw source preservation
   |
   v
Parsing
   |
   v
Normalization
   |
   v
Geospatial analysis / imagery processing
   |
   +--> Coverage (application flights)
   +--> Flight statistics
   +--> Application analysis where supported
   +--> Derived imagery layers (reconnaissance flights, §10a)
   +--> Observations (proposed, then accepted/amended/rejected, §7)
   +--> Data completeness
   +--> Discrepancies
   |
   v
Interactive map
   |
   +--> Customer report (delivery recorded, §23)
   +--> Technical export
   +--> Other documents
   |
   v
Invoice / completion
```

Specific workflow steps may be optional. When an operator opts out of a supported step, the system must record that the step was skipped rather than treating it as completed.

---

## 9. Flight Data Architecture

Flight data comes from multiple possible sources.

Initial sources:
- DJI KML
- XAG KML
- uploaded supporting reports
- operator-entered information

Future sources:
- DJI Agras platform/account integrations
- richer telemetry
- additional drone manufacturers
- APIs or partner systems

All sources are converted into a normalized internal flight model.

```text
Raw DJI KML ----Raw XAG KML -----+--> Parser --> Normalized Flight
Other source ----/
```

### Important rule

A KML flight log is not automatically a complete telemetry/application record.

For example:
- route geometry may be available
- task metadata may be available
- point-level telemetry may not be available
- flow/application-rate data may not be available

The system must represent these distinctions explicitly.

---

## 10. Flight Processing Pipeline

```text
Upload
  |
  v
File validation
  |
  v
Secure raw-file storage
  |
  v
Source detection
  |
  v
Parser
  |
  v
Normalized data
  |
  v
Validation
  |
  v
Geospatial analysis
  |
  v
Persist analysis results
  |
  v
Generate map/report data
  |
  v
Optional document generation
```

The original source file must never be overwritten by parsing.

Every processing run should record the parser/software version used.

---

## 10a. Imagery Processing Architecture

A `reconnaissance` flight (§7, §9) produces still imagery, which must be processed into georeferenced layers before it is useful on the map or as input to an observation.

`ProcessedLayer`:

```text
ProcessedLayer
├── id
├── organization_id
├── flight_id            (the reconnaissance flight it was derived from)
├── kind                  (orthomosaic | elevation_model | index (e.g. NDVI) |
│                          application_track | coverage_polygon)
├── raster_ref / geometry_ref
├── captured_at
├── processing_engine
├── processing_engine_version
├── parameters             (stored so a result is reproducible)
└── provenance               (§14)
```

### Pipeline

```text
Reconnaissance flight images (still, geotagged)
  |
  v
ProcessingRun created (task_type = "imagery_process", §17)
  |
  v
Celery task queues the run against the processing engine's REST API
  |
  v
Engine produces orthomosaic / elevation model / index layer(s)
  |
  v
Result written to object storage via StorageService (§11)
  |
  v
ProcessedLayer record(s) created, linked to the source Flight
```

Processing runs in-house and self-hosted, through an OpenDroneMap-family engine (an ODM/NodeODM-class REST API), so that no imagery leaves EU infrastructure and no third-party desktop tool sits in the operator's workflow (SECURITY.md §22). Importing an already-processed orthomosaic from other software must also be supported as an alternative input path; in-house processing is the default, not the only option.

### Decisions and constraints

- **Fork choice is an ADR (§30), not an implementation detail.** The OpenDroneMap project split into two parallel forks in April 2026 (ODM/NodeODM/ClusterODM versus ODX/NodeODX/ClusterODX). Pick one deliberately and record the reasoning; do not let this be decided implicitly by whichever package happens to get installed first.
- **Input requirement:** images must be still, with embedded GPS coordinates. Without geotags, ground control points are required. Validate this at upload time and fail with a specific, useful error rather than a generic processing failure.
- **Output quality requires parameter tuning per crop type.** The `parameters` field above exists so a given layer's settings are known and a result can be reproduced or re-tuned, not just regenerated with defaults.

### Relationship to other domains

- A `ProcessedLayer` may be the source an observation (§7) was identified from.
- Imagery processing is a `ProcessingRun` like flight parsing (§17); it is retried, tracked and audited through the same mechanism, not a separate one.
- `ProcessedLayer` is additive to the normalized flight model (FLIGHT_DATA_SPEC.md §7) — a `reconnaissance` flight's absence of `application`/`coverage` data is expected, not a quality warning, precisely because its output lives here instead.

---

## 11. Raw Files and Object Storage

Original source files and generated documents live in object storage, not PostgreSQL.

Examples:
- `.kml`
- `.kmz`
- `.zip`
- source reports
- PDFs
- customer documents
- generated reports
- invoices
- reconnaissance imagery and processed layers (§10a)

The database stores metadata and references.

### Storage abstraction

Application code should use an internal interface such as:

```text
StorageService
├── upload()
├── download()
├── delete()
├── create_signed_url()
└── get_metadata()
```

Business logic must not be tightly coupled to a specific storage vendor.

### Source file integrity

For important source files, store at least:
- SHA-256 checksum
- original filename
- MIME/type information
- upload timestamp
- uploader
- organization
- job
- storage key
- parser version when processed

---

## 12. Database Architecture

PostgreSQL is the system of record.

PostGIS is enabled for spatial data.

Typical relationships:

```text
Organization
  |
  +-- Users
  |
  +-- Customers
  |
  +-- Properties (organization-owned)
  |     |
  |     +-- PropertyBoundaries (versioned, §7)
  |
  +-- Jobs (references exactly one Customer and one Property)
        |
        +-- Flights (flight_type: reconnaissance | application)
        |     |
        |     +-- ProcessingRuns
        |     +-- FlightSourceLinks (a Flight may have one primary source
        |     |     file and several enrichment source files - FLIGHT_DATA_SPEC.md
        |     |     §2a; docs/adr/0002-multi-source-flight-and-xlsx-enrichment.md)
        |     +-- ProcessedLayers (reconnaissance flights, §10a)
        |
        +-- Observations (§7, may link to a ProcessedLayer and/or a follow-up Flight)
        +-- Documents
        +-- Quotes
        +-- Reports
        |     +-- ReportDeliveries (§23)
        +-- Invoices
```

A Property (field/parcel) belongs to the Organization, not to a single Customer. A Job references one Customer and one Property independently, so the same Property can be reused across Jobs for different Customers over time (contracted work, change of billing party, leased land). See PROJECT_SPEC.md §5 for the product-level rationale.

Spatial data uses the PostGIS `geometry` type, not `geography` (§15), with appropriate spatial (GIST) indexes.

Database schema changes must use Alembic migrations.

---

## 13. Multi-Tenancy

The application is multi-tenant from the beginning.

Most organization-owned records must have an explicit organization relationship.

Every organization-owned table must have an explicit, non-nullable `organization_id` column. This applies to, at minimum:
- customers
- properties
- property boundaries
- jobs
- flights
- flight source files
- processing runs
- processed layers
- observations
- documents
- reports
- report deliveries
- quotes
- invoices
- audit records
- compliance configuration
- any other table holding organization-owned business data

There is no "single-tenant first, add `organization_id` later" phase: `organization_id` is present in the very first migration for every table above.

### RLS implementation pattern (decision)

Tenant isolation is enforced in two layers, and cross-tenant access must be impossible through either layer alone — including a malicious user manually substituting another organization's object ID into an otherwise-valid, authenticated API request.

**1. Primary: application-layer authorization.** The backend connects to PostgreSQL using a dedicated least-privilege application role (`app_user`): not the Supabase `service_role`, not a per-end-user Postgres role, and explicitly **not** granted the `BYPASSRLS` attribute. Every repository/query method for an organization-owned table requires an explicit `organization_id` obtained from the authenticated request context (§19); there is no code path that queries or writes a tenant-owned table without it.

**2. Defense-in-depth: Row Level Security via a request-scoped session variable.** This is the one concrete, safe RLS pattern used everywhere in this system — do not invent a different one per table or per feature:

- Every organization-owned table has RLS enabled and forced:
  ```sql
  ALTER TABLE customers ENABLE ROW LEVEL SECURITY;
  ALTER TABLE customers FORCE ROW LEVEL SECURITY;
  ```
  `FORCE` ensures RLS applies even if a future migration makes `app_user` the table owner (owners bypass RLS by default unless forced).
- Policies read a Postgres session-local setting, with a **fail-closed** default when it is unset:
  ```sql
  CREATE POLICY tenant_isolation_select ON customers
    FOR SELECT
    USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);

  CREATE POLICY tenant_isolation_write ON customers
    FOR INSERT WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
    ;
  -- equivalent USING/WITH CHECK policies for UPDATE and DELETE
  ```
  `current_setting(..., true)` returns `NULL` instead of raising when the setting is missing; `NULL = organization_id` is never true, so an unset session variable yields **zero rows**, not all rows — a bug that forgets to set the variable fails safe.
- At the start of every request's database transaction, the backend executes:
  ```python
  await session.execute(text("SET LOCAL app.current_org_id = :org_id"), {"org_id": str(organization_id)})
  ```
  `SET LOCAL` is transaction-scoped: it is automatically cleared when the transaction commits or rolls back, so it is safe to reuse pooled connections across unrelated requests/organizations — never use `SET SESSION` for this value, since that would leak across a pooled connection.
- Celery workers apply the identical pattern: each task opens its own database session/transaction and issues the same `SET LOCAL app.current_org_id = ...` (sourced from the `ProcessingRun.organization_id`, §17) before touching any tenant-owned table.

The backend must never use the Supabase `service_role` key for ordinary request handling, since that key bypasses RLS entirely; it is reserved for specific administrative/migration tasks run outside the normal request/worker path, and must never reach browser/client code (§5, §19; SECURITY.md §7).

Because both layers independently derive `organization_id` from the same server-validated source (never from a client-supplied value), a manually altered object ID in a request either resolves to a row the application-layer query already excluded, or — if that check were ever missing — is excluded again by RLS. Automated tests must verify both layers independently (TESTING.md §9, §10).

---

## 14. Provenance

Important values must retain provenance.

The canonical provenance schema is defined once, in FLIGHT_DATA_SPEC.md §15, and is used everywhere a derived/imported value is stored — not only for flight data. It must be able to answer:

```text
What is the value, in its canonical internal unit?
What was the original source value and unit, if any?
Where did it come from (file, field)?
Was it SOURCE, CALCULATED, INFERRED, USER_ENTERED or EXTERNAL_REFERENCE (§8 of FLIGHT_DATA_SPEC.md)?
If calculated/inferred, by which method and version?
Which parser/software version produced it?
```

Example (canonical internal value; hectares shown only for presentation):

```text
normalized_value: 47600
normalized_unit: m2          # canonical internal unit per FLIGHT_DATA_SPEC.md §9
derivation_type: CALCULATED
calculation_method: coverage calculation
calculation_version: 1
source_format: DJI_KML
# presentation layer renders this as 4.76 ha; ha is never the stored unit
```

This is essential for customer trust, debugging and future audit/legal use. Do not create a second, differently-shaped provenance structure elsewhere in the codebase or documentation — extend the canonical schema instead. This includes the PROJECT_SPEC.md §13a Application record and ProcessedLayer parameters (§10a).

---

## 15. Geospatial Architecture

Geospatial calculations should be split appropriately between:

### PostGIS
For:
- spatial queries
- intersections
- containment
- spatial indexes
- large dataset operations

### Python/Shapely
For:
- parser-level geometry handling
- geometry transformations
- specialized calculations
- coverage algorithms

### pyproj
For:
- coordinate reference system transformations
- distance/area calculations where appropriate

Coordinate reference systems must be explicit. The system must not silently assume that raw coordinates are in a projected metric CRS.

### Spatial storage and calculation strategy (decision)

- All geometry columns use the PostGIS `geometry` type, not `geography`. `geometry` gives predictable, better-performing behavior for the buffer/intersection-heavy coverage algorithms this product needs (§13 PROJECT_SPEC.md), and `geography`'s spherical calculations are unnecessary at field scale.
- Geometries are **stored** in WGS84 (EPSG:4326) — the CRS KML/GPS sources natively provide — so raw data is preserved without lossy reprojection on ingest.
- Area, distance and coverage **calculations** are performed after transforming the relevant geometry into an appropriate projected metric CRS selected per job, using the field's centroid longitude to pick the correct UTM zone (EPSG:326xx north / 327xx south). This keeps planar-geometry error negligible at the size of a single field or flight, without hard-coding one national grid.
- The calculation CRS (EPSG code) used for a given derived value is recorded in that value's provenance record (§14; FLIGHT_DATA_SPEC.md §15) so results remain reproducible and auditable.
- A coverage or comparison calculation involving a Property must resolve the `PropertyBoundary` version valid on the relevant flight's date (§7), not the current boundary.
- See FLIGHT_DATA_SPEC.md §10 for the parser/normalization-level detail of this rule.

---

## 16. Interactive Map Architecture

The map is a primary product output, not merely a visualization added after report generation.

Possible layers:
- field boundary
- flight route
- calculated coverage
- application rate
- application/flow data
- imagery/derived layers (§10a)
- observations (§7)
- environmental information
- legal/compliance zones

Each layer has:
- data source
- availability state
- visualization state
- provenance

The UI must distinguish:
- source-reported values
- calculated values
- unavailable values

---

## 17. Background Jobs

Long-running operations must use background workers where appropriate.

### Terminology: Job vs. ProcessingRun

"Job" is reserved exclusively for the business/operational assignment defined in PROJECT_SPEC.md §3 (customer, property, quote, flights, invoice, etc.). A background/async unit of work (Celery task execution, flight parsing attempt, imagery processing attempt, report generation attempt) is called a **ProcessingRun**, never a "job," to avoid collision with the business entity.

`ProcessingRun` is a single cross-domain entity used by every kind of background execution — flight parsing is its first and primary use case, but imagery processing (§10a), report generation, bulk imports and future async work reuse the same table/model rather than each domain inventing its own status-tracking mechanism. A `ProcessingRun` record has, at minimum:

```text
ProcessingRun
├── id
├── organization_id        (tenant scope, §13)
├── task_type               (e.g. "flight_parse", "imagery_process", "report_generate",
│                            "bulk_import")
├── status                   (PENDING | RUNNING | SUCCEEDED | FAILED | RETRYING)
├── attempt                   (retry counter)
├── max_attempts
├── source_file_id             (nullable — set when the run processes an uploaded file)
├── job_id                      (nullable — set when the run belongs to a business Job)
├── parser_version               (nullable — set for parsing runs)
├── calculation_version            (nullable — set for calculation/analysis runs)
├── result_dataset_version          (identifies which normalized/derived dataset this run produced)
├── error                            (nullable — structured error detail on failure)
├── created_at
├── started_at
└── finished_at
```

A `Flight`'s source file has one-to-many `ProcessingRun`s over time (§9, §10; FLIGHT_DATA_SPEC.md §4, §17). Processing must be safely retryable: a retried `ProcessingRun` produces a new attempt with its own `result_dataset_version` rather than mutating a partially-written result in place, so a crashed or retried run cannot leave corrupted or duplicated business records.

**Broker/result-backend decision:** Redis is the Celery broker. Celery's Redis *result backend* is not used as a source of truth — the `ProcessingRun` row in PostgreSQL is the single authoritative status ledger, updated by the worker task itself as it progresses. This avoids two independent, potentially inconsistent status systems (Celery task state vs. business processing state); the frontend and API only ever read `ProcessingRun`, never Celery task IDs/state directly.

Examples:
- large file parsing
- ZIP/KMZ processing
- flight normalization
- geospatial analysis
- coverage calculations
- imagery processing (§10a)
- PDF/report generation
- bulk imports
- external synchronization

The API should return a processing state rather than keeping an HTTP request open for expensive work.

Conceptually:

```text
POST /flight-upload
       |
       v
Create ProcessingRun
       |
       v
Return ProcessingRun status
       |
       v
Worker processes asynchronously
```

---

## 18. API Architecture

FastAPI exposes a versioned API.

Example:

```text
/api/v1/organizations
/api/v1/customers
/api/v1/jobs
/api/v1/flights
/api/v1/documents
/api/v1/reports
```

API schemas are defined with Pydantic.

OpenAPI is generated from the FastAPI application.

Breaking API changes require an explicit versioning/migration strategy.

---

## 19. Authentication and Authorization

Supabase Auth is the initial identity provider.

The backend must validate authentication tokens and resolve:
- user identity
- organization membership
- role
- permissions

### Request-time auth flow (decision)

1. Frontend authenticates against Supabase Auth directly (§5) and attaches the resulting JWT as a bearer token on every API request.
2. FastAPI validates the JWT signature/expiry against Supabase's public keys on every request (no implicit trust of client-supplied claims).
3. The backend resolves organization membership and role from its own `organizations`/`users` tables (not solely from JWT claims), since role/membership can change and must not require a new token to take effect.
4. The resolved `organization_id` is used both for explicit query scoping and to set the `app.current_org_id` session variable that RLS policies check (§13).

This keeps Supabase strictly as an identity provider; it never becomes an implicit source of authorization truth.

Roles should be explicit.

Example initial roles:
- organization owner
- administrator
- operator
- office/staff
- read-only/customer (if customer portal is later enabled)

Authorization must happen on the backend.

---

## 20. Security Requirements

Minimum production requirements:

- HTTPS
- secure authentication
- server-side authorization
- tenant isolation
- secret management through environment/secret infrastructure
- no secrets in Git
- no debug mode in production
- upload size limits
- file type validation
- safe XML parsing
- secure ZIP/KMZ extraction
- path traversal protection
- malware scanning where appropriate
- rate limiting
- secure cookies/tokens
- dependency/security scanning
- database backups
- audit logging
- minimal sensitive data in logs
- data protection/retention policy (see SECURITY.md §22)

### File parsing

XML must be parsed using a secure parser/configuration. Untrusted XML must not be processed with unsafe entity expansion behavior.

ZIP/KMZ extraction must protect against:
- path traversal
- excessive compression ratios
- huge extracted payloads
- unexpected file types

---

## 21. Audit Logging

Important events must be recorded.

Examples:
- login/security events
- customer creation/update
- job creation/update
- file upload
- flight import
- flight reprocessing
- imagery processing (§10a)
- observation accepted/amended/rejected (§7)
- compliance check execution
- report generation
- report delivery (§23)
- document creation/deletion
- invoice changes
- permission changes

Audit records should contain enough information to reconstruct important system actions without storing unnecessary sensitive information.

### Immutability enforcement (decision)

Audit tables are append-only, enforced at the database grant level: the application's database role has `INSERT` and `SELECT` on audit tables but no `UPDATE` or `DELETE` privilege. No API endpoint issues updates or deletes against audit records. There is intentionally no application code path that can modify or remove an audit entry.

This creates a tension with GDPR erasure requests (SECURITY.md §22): audit rows containing personal data are anonymized/pseudonymized in place (e.g. replacing a name with a reference to a deleted-subject record) rather than deleted, per SECURITY.md §22.

---

## 22. Compliance Architecture

Compliance data is a separate domain.

The system should distinguish:

1. authoritative external source
2. stored source/version
3. machine-readable rule/check
4. result
5. operator acknowledgement where required

The AI layer must not independently invent legal requirements.

A compliance result should have:
- source
- source version/date
- jurisdiction
- effective date
- rule/check identifier
- result
- explanation
- timestamp

---

## 23. Reporting Architecture

Reports are generated from persisted structured data.

The report generator must not independently recalculate business-critical values using hidden logic.

Customer reports should be derived from the same normalized/analysis data shown in the application, and are one of two views over the same underlying job data — an internal view showing every finding, and a customer view that may omit detail but must never contradict the internal view (PROJECT_SPEC.md §15).

Outputs may include:
- customer PDF
- technical export
- coverage map export
- source-data package

The interactive web application remains the primary rich presentation.

**Sending a report is a recorded, immutable event**, not merely a generated file. A `ReportDelivery` record captures: the frozen report version delivered, `sent_at`, recipient, channel, a link, the link's expiry, and `opened_at` once known. Once sent, a report version is never edited in place — a correction produces a new report version and a new `ReportDelivery`, and both remain visible in the job's history. Delivery links follow the signed-URL rules in SECURITY.md §12. This is what makes the legal delivery obligation in PROJECT_SPEC.md §13a provable after the fact, not just a process the operator is trusted to have followed.

---

## 24. Document Architecture

Documents are associated with a job/customer and stored in object storage.

Documents should have metadata:
- type
- filename
- version
- created/generated timestamp
- created by
- source/template version
- job/customer relationship

Generated documents should be reproducible from stored structured data and a known template/version.

---

## 25. Observability

The production system should provide:
- structured application logs (JSON, not free-text) from both the API and Celery workers
- a request correlation ID generated at the API edge and propagated into log lines, ProcessingRun records and any Celery task it enqueues, so a single request/upload can be traced end to end across process boundaries
- error tracking with safe, sanitized reporting (no secrets, no full file contents, no raw personal data in error payloads)
- `ProcessingRun` status as the primary window into worker/job health (§17); additionally, a basic worker liveness/heartbeat check so a stalled or crashed worker pool is visibly distinguishable from "no work queued"
- health check endpoints for the API (liveness/readiness) suitable for use by the deployment platform
- basic performance metrics (request latency, queue depth, ProcessingRun duration)

Logs must not contain unnecessary customer or sensitive information, and API error responses must never leak stack traces or internal implementation details to the client (SECURITY.md §16).

---

## 26. Configuration and Secrets

Configuration must be environment-based.

Never commit:
- API keys
- database passwords
- authentication secrets
- production credentials
- private certificates

Provide:
- `.env.example`
- local development configuration
- production secret configuration

---

## 27. CI/CD

Every pull request should run, as appropriate:

1. backend linting
2. backend tests
3. frontend linting
4. TypeScript checks
5. frontend build
6. integration tests
7. security/dependency checks
8. end-to-end tests for critical workflows

Production deployment should be separated from development.

---

## 28. Testing Strategy

### Unit tests
For:
- parsers
- normalizers
- validators
- calculations
- permissions

### Integration tests
For:
- database
- API
- file processing
- storage
- background jobs

### Geospatial tests
Use known geometries and tolerances.

### End-to-end tests
Use Playwright for critical browser workflows.

### Regression fixtures

Real/demo drone files are retained as test fixtures.

Initial fixtures:
- DJI Agras demo KML files
- XAG demo KML

Tests should verify known fields and expected parsing behavior.

---

## 29. AI Coding Agent Rules

Claude Code and other coding agents must follow these rules:

1. Read the architecture/specification documents before making architectural changes.
2. Do not replace the chosen stack without explicit approval.
3. Do not introduce microservices without explicit approval.
4. Do not remove tests to make a change pass.
5. Do not disable security controls to simplify development.
6. Do not store secrets in source code.
7. Do not modify production schema without a migration.
8. Do not delete databases to solve schema problems.
9. Do not invent missing flight data.
10. Do not present calculated data as source data.
11. Do not silently change legal/compliance rules.
12. Do not expose one organization's data to another.
13. Add tests for new core functionality.
14. Prefer small, reviewable changes.
15. Explain architectural deviations before implementing them.
16. Do not duplicate business logic between frontend and backend; the backend/domain layer is authoritative (§5).
17. Do not perform unrelated refactors while implementing a feature (TESTING.md §22).
18. Do not write speculative code for capabilities not yet required by the current milestone (§18 PROJECT_SPEC.md).
19. Do not let a system-generated observation reach a customer-facing surface without a recorded human acceptance (§2.8, §7).
20. Do not pick or switch the imagery-processing engine fork (§10a) without recording an ADR (§30).

---

## 30. Architecture Decision Records

Important architectural changes should be documented as ADRs.

Example:

```text
docs/
└── adr/
    ├── 0001-modular-monolith.md
    ├── 0002-postgresql-postgis.md
    ├── 0003-maplibre.md
    └── ...
```

An ADR should state:
- context
- decision
- alternatives considered
- consequences

---

## 31. Initial Deployment Philosophy

Development:
- local Docker-based dependencies where practical
- local development database/storage configuration
- seeded demo data

Production:
- managed PostgreSQL/Supabase
- managed object storage
- managed deployment for frontend/backend where appropriate
- HTTPS
- backups
- monitoring
- separate production credentials

The exact hosting vendor is deliberately not hard-coded into the application architecture.

---

## 32. Non-Goals for the First Architecture Phase

Do not introduce these without a concrete requirement:

- Kubernetes
- microservices
- separate GIS services (geospatial logic lives in the backend/PostGIS, §15, not a standalone service)
- Kafka
- service mesh
- custom identity provider
- custom database engine
- custom object-storage infrastructure (use the `StorageService` abstraction over managed/S3-compatible storage, §11)
- distributed event bus
- AI agent deciding legal compliance
- fully automated pesticide/legal recommendations
- AI agent diagnosing crop condition from imagery (§7 — the system measures and flags; a human names the cause)

The architecture must remain capable of supporting these later if the product genuinely requires them, but they are not prerequisites for the initial production system.

---

## 33. Definition of Architectural Success

The architecture is successful if:

- a new developer can understand the system boundaries
- Claude Code can implement features without inventing architecture
- customer data is tenant-isolated
- original flight files remain recoverable
- every important derived value has provenance
- DJI/XAG parsers can evolve independently
- geospatial calculations are testable
- the interactive map can grow with new layers
- the database can evolve through migrations
- the application can scale without immediately becoming microservices
- major infrastructure components can be replaced without rewriting business logic