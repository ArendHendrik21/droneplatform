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
- presence of route
- timestamp availability
- task metadata availability
- application metadata availability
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

Use an isolated test database.

Never use production data in automated tests.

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

Important: report tests must ensure missing values are not rendered as zero or fabricated information.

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
Download/view report
```

---

## 15. Security E2E Tests

At minimum:
- unauthorized user cannot access protected routes
- organization A cannot access organization B data
- private documents cannot be accessed without authorization
- customer role cannot access operator/admin functionality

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

Real flight fixtures may only be committed where their distribution/use rights permit it.

---

## 19. Determinism

Tests should be deterministic.

Avoid:
- current real weather
- live legal APIs
- current exchange rates
- random external services

unless the test explicitly mocks/freezes the external dependency.

External services should have integration tests separated from deterministic unit/regression tests.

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
