# TESTING.md

## 1. Purpose

Testing exists to prevent AI-assisted development from turning the platform into an unreliable collection of code that merely appears to work.

Tests are part of the architecture.

The goal is not maximum test count. The goal is high confidence in business-critical behavior.

---

## 2. Testing Principles

1. Test business-critical behavior.
2. Test security boundaries.
3. Test calculations with known expected results.
4. Use real/demo drone files as regression fixtures where permitted.
5. Do not delete or weaken tests to make implementation pass.
6. Prefer deterministic tests.
7. Test failure cases, not only happy paths.
8. Keep tests readable enough for humans to review.

---

## 3. Test Levels

The project uses four main levels:

```text
Unit
  ↓
Integration
  ↓
Geospatial/data regression
  ↓
End-to-end
```

---

## 4. Unit Tests

Unit tests cover isolated logic.

Examples:
- KML field extraction
- unit conversion
- coordinate transformation helpers
- normalization
- validation
- permission decisions
- report formatting helpers
- checksum generation

Unit tests should not require external services unless explicitly intended.

---

## 5. Parser Tests

Every supported parser must have tests.

For each parser verify:
- source detection
- successful parsing
- expected fields
- missing fields
- malformed input
- invalid coordinates
- unsupported structures
- units
- timestamps
- geometry
- warnings
- correct `flight_type` assignment (`reconnaissance` vs `application`, FLIGHT_DATA_SPEC.md §7) where the source distinguishes the two; where it does not, that the flight is left for operator classification rather than guessed

---

## 6. Real Flight Fixtures

Where legally permitted, real/demo source files should be stored as fixtures.

Example:

```text
tests/fixtures/
├── dji/
│   ├── example_01.kml
│   ├── example_02.kmz
│   └── ...
└── xag/
    └── example_01.kml
```

These fixtures become regression tests.

If a parser changes, the existing files must continue to produce compatible normalized results unless a documented change is intended.

---

## 7. Flight Regression Tests

For each fixture, maintain expected facts such as:

- detected source
- `flight_type` (FLIGHT_DATA_SPEC.md §7)
- presence of route
- timestamp availability
- task metadata availability
- application metadata availability (expected present for `application` fixtures, expected absent — not a warning — for `reconnaissance` fixtures, §14 below)
- geometry type
- expected warnings
- expected units

Do not hard-code every implementation detail of the parser.

Test the stable data contract.

---

## 8. Geospatial Tests

Geospatial calculations require known geometries.

Examples:

```text
Field: known polygon
Route: known line
Expected coverage: known range
```

Use tolerances where floating-point calculations require them.

Tests must verify:
- area
- intersection
- containment
- buffers
- coverage
- CRS transformations
- that a coverage calculation for a given flight resolves and uses the `PropertyBoundary` version valid on that flight's date (ARCHITECTURE.md §7, §15), not the property's current boundary — verify with a property that has at least two boundary versions with different geometries and confirm an old flight's coverage is unaffected by a later boundary change

Never test geographic calculations only by checking that a number is non-null.

---

## 9. Database Integration Tests

Integration tests should verify:
- migrations
- creation of organizations
- tenant isolation, including that Row Level Security policies reject cross-organization access even when the application-layer scoping is bypassed in the test (proving RLS is a real second layer, not just a passive config flag), and that RLS fails closed — a query executed without `app.current_org_id` set returns zero rows, never all rows (ARCHITECTURE.md §13)
- customer/job relationships, including a property referenced by jobs belonging to different customers
- flight persistence
- spatial columns/indexes
- document metadata
- audit records, including that the database role cannot UPDATE/DELETE an existing audit row (append-only enforcement, SECURITY.md §14)
- `PropertyBoundary` versioning: creating a new version does not modify or delete a prior version, and each version's `valid_from`/`valid_to` correctly bounds it (ARCHITECTURE.md §7)
- the quoted/executed/invoiced comparison (PROJECT_SPEC.md §18) correctly reflects underlying Quote, Flight/coverage and Invoice records, and correctly flags a difference when one exists

Use an isolated test database.

Never use production data in automated tests.

---

## 9a. Observation Tests

Observations (ARCHITECTURE.md §7; PROJECT_SPEC.md §3a) have accountability rules that must be enforced in code, not only documented. Test:

- a system-generated observation is created with status `proposed` and no `signed_by` — never `accepted` by default
- an observation only transitions to `accepted`/`amended`/`rejected` through an explicit authenticated user action, which records `signed_by` and `signed_at`
- a `proposed` observation is retrievable through internal/operator-facing endpoints but is excluded from any customer-facing report or export (§13a below) until accepted
- an observation's category/description field rejects or flags disease/pest/cause-style language when its origin is `system_proposed` — the system proposes a measurement or deviation, not a diagnosis (SECURITY.md §21)
- an observation correctly links to its source `ProcessedLayer` and, where applicable, to the follow-up flight/application that resulted from it
- observations for a given property remain queryable across seasons/years

---

## 10. API Tests

Test:
- successful requests
- authentication failures
- authorization failures
- cross-tenant access attempts
- validation errors
- missing resources
- duplicate uploads
- processing status
- pagination
- data subject export/erasure requests (SECURITY.md §22): export returns the expected personal data, erasure anonymizes personal identifiers while preserving records under legal retention (e.g. invoices, audit logs)
- full-dossier export (PROJECT_SPEC.md §22; SECURITY.md §22 "Portability beyond GDPR export"): an organization's export includes source files, derived imagery layers, observations, reports, quotes, invoices and audit history, in the stated open formats

A test should confirm that a user from organization A cannot retrieve organization B's job even if the ID is known.

---

## 11. File Upload Tests

Test:
- valid KML
- valid KMZ
- oversized file
- wrong MIME type
- malformed XML
- malicious XML patterns
- zip path traversal
- oversized archive
- duplicate checksum uploaded to the same job (rejected by default, existing file/ProcessingRun referenced; explicit reprocess/force-reupload overrides work as designed in FLIGHT_DATA_SPEC.md §18)
- duplicate checksum uploaded to a different job in the same organization (allowed, non-blocking warning surfaced)
- processing failure
- reconnaissance images without embedded GPS coordinates are rejected at upload with a specific, actionable error (ARCHITECTURE.md §10a), not a generic processing failure

The original uploaded file must remain available after processing failure.

---

## 12. ProcessingRun / Background Worker Tests

Test:
- ProcessingRun creation (distinct from the business Job, ARCHITECTURE.md §17)
- successful processing
- retry behavior
- failure state
- idempotency (duplicate-upload behavior per §11 above)
- status updates
- worker/database interaction
- `task_type = "imagery_process"` runs (ARCHITECTURE.md §10a): a successful run produces the expected `ProcessedLayer` record(s) with `processing_engine`, `processing_engine_version` and `parameters` populated; a failed run leaves no partial/corrupted `ProcessedLayer` and does not leave the `ProcessingRun` falsely marked as succeeded

A failed worker must not leave a ProcessingRun falsely marked as completed, and must not leave the business Job in an inconsistent state.

---

## 13. Report Tests

Reports must be tested against structured data.

Verify:
- customer information
- job information
- flight information
- coverage values
- units
- unavailable values
- maps
- document metadata
- accepted observations are included where relevant; `proposed`/`rejected` observations never appear
- the job-level `Application` record (PROJECT_SPEC.md §13a) renders with correct provenance per field (flight-derived vs job-inherited vs operator-entered), distinct from the per-flight application data described in FLIGHT_DATA_SPEC.md §13

Important: report tests must ensure missing values are not rendered as zero or fabricated information.

**Internal/customer consistency:** for a given job, generate both the internal view and the customer report and assert that every finding present in the customer report also appears, in substance, in the internal view — the customer report must never state something the internal view does not support (PROJECT_SPEC.md §15). Separately assert that the internal view may legitimately contain findings the customer report omits.

---

## 13a. Report Delivery Tests

Test the `ReportDelivery` event (ARCHITECTURE.md §23; PROJECT_SPEC.md §15) as its own unit, not only as a side effect of report generation:

- sending a report creates a `ReportDelivery` recording the frozen report version, recipient, channel, `sent_at`, link and link expiry
- the delivered report version is immutable: attempting to alter a report after its `ReportDelivery` exists either fails or produces a new version with a new `ReportDelivery`, never an in-place edit
- both the original and a corrected delivery remain visible in the job's history after a correction
- the delivery link is a short-lived signed URL scoped to that one report version (SECURITY.md §12); it stops resolving after its recorded expiry
- `opened_at` is recorded when the link is used, and is not required for the delivery to be considered valid evidence of sending

---

## 14. End-to-End Tests

Use Playwright.

Critical workflow:

```text
Login
  ↓
Create customer
  ↓
Create job
  ↓
Upload flight
  ↓
Wait for processing
  ↓
Open flight
  ↓
View map
  ↓
View flight information
  ↓
Generate report
  ↓
Send report (ReportDelivery created)
  ↓
Download/view report
```

A secondary end-to-end flow should exercise the reconnaissance path where it is in scope for the milestone being tested: upload reconnaissance images, wait for imagery processing, view the resulting layer on the map, create an observation from it, accept the observation, and confirm it appears in a subsequently generated report.

---

## 15. Security E2E Tests

At minimum:
- unauthorized user cannot access protected routes
- organization A cannot access organization B data
- private documents cannot be accessed without authorization
- customer role cannot access operator/admin functionality
- a `proposed` observation is not reachable through any customer-facing route or export, even by direct ID (SECURITY.md §21, §23)
- an expired `ReportDelivery` link no longer serves the report (SECURITY.md §12)

---

## 16. Frontend Tests

Test important UI behavior such as:
- form validation
- loading states
- error states
- empty states
- map layer controls
- unavailable-data display
- processing states
- observation accept/amend/reject controls, including that an unaccepted observation is visually distinguished from an accepted one
- imagery layer toggling on the map (orthomosaic, elevation model, index — ARCHITECTURE.md §10a)

Do not attempt to test every visual pixel.

---

## 17. CI Requirements

Every pull request should run appropriate checks:

```text
Ruff
  ↓
pytest
  ↓
TypeScript check
  ↓
ESLint
  ↓
Frontend build
  ↓
Integration tests
  ↓
Playwright critical flows
```

A failed required check blocks merge.

---

## 18. Test Data

Use synthetic or permitted demo data.

Never put real customer production data into the repository.

Real flight fixtures may only be committed where their distribution/use rights permit it. The same restriction applies to any real reconnaissance imagery used as an imagery-processing fixture (§8a-equivalent fixtures under `tests/fixtures/imagery/`, once available) — synthetic or explicitly licensed demo imagery only.

---

## 19. Determinism

Tests should be deterministic.

Avoid:
- current real weather
- live legal APIs
- current exchange rates
- random external services

unless the test explicitly mocks/freezes the external dependency.

External services should have integration tests separated from deterministic unit/regression tests. Imagery-processing tests that exercise the real ODM/NodeODM-family engine (ARCHITECTURE.md §10a) are integration tests and must be separated from deterministic unit tests of the surrounding pipeline (ProcessingRun creation, storage writes, ProcessedLayer persistence), which should run against a mocked/stubbed engine response.

---

## 20. Coverage

Code coverage is a signal, not the primary objective.

Prioritize coverage of:
- authentication/authorization
- tenant isolation
- parsers
- normalization
- geospatial calculations
- financial calculations
- document generation
- critical API workflows
- observation accountability rules (§9a)
- report delivery immutability (§13a)
- property boundary version resolution (§8, §9)

A high percentage with poor assertions is not considered good testing.

---

## 21. Database Migration Tests

Every migration should be tested as part of CI.

Never solve a schema change by:
- deleting the database
- deleting tables manually
- recreating production data

Migrations must be forward-compatible with the intended deployment process.

---

## 22. AI Coding Workflow

For every significant AI-generated change:

1. Read relevant specification.
2. Inspect existing implementation.
3. Make the smallest reasonable change.
4. Add/update tests.
5. Run tests.
6. Review diff.
7. Commit when stable.

Claude Code must not be allowed to make broad unrelated refactors during a feature implementation unless explicitly requested.

---

## 23. Regression Policy

A previously passing test should not be removed merely because a new implementation makes it inconvenient.

If behavior intentionally changes:
- update the specification
- update the test
- document why

---

## 24. Definition of Done

A feature is done when:
- implementation is complete
- relevant tests exist
- security implications are addressed
- migration exists if schema changed
- lint/type checks pass
- integration tests pass where applicable
- critical E2E workflow remains functional
- no unrelated regressions are introduced
- the Git diff has been reviewed