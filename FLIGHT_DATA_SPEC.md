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

The platform must be designed so additional manufacturers/formats can be added through adapters.

```text
DJI adapter ----XAG adapter -----+--> Normalized Flight
Future adapter --/
```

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

A flight source should move through explicit states:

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

A failed source can be reprocessed with a newer parser version.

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

The normalized model should contain, where available:

```text
Flight
├── identity
│   ├── id
│   ├── source_file_id
│   ├── source_type
│   └── source_version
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
├── timing
│   ├── started_at
│   ├── ended_at
│   └── duration
│
├── geometry
│   ├── route
│   ├── points where available
│   ├── field boundary
│   └── coverage
│
├── task
│   ├── task type
│   ├── task metadata
│   └── source-specific metadata
│
├── application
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

---

## 11. Route Geometry

The normalized flight should expose the actual available route geometry.

Possible representations:
- LineString/MultiLineString
- ordered point/telemetry records where available

The system must preserve source ordering where meaningful.

Route geometry must not be interpreted as application coverage automatically.

---

## 12. Coverage

Coverage is a calculated concept unless the source explicitly provides authoritative coverage geometry.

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

Application information must only be shown when actually supported by the source.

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

---

## 14. Flight Quality

The normalized flight should have a data-quality summary.

Possible warnings:

- route missing
- timestamps missing
- field boundary missing
- application data unavailable
- unsupported source element
- invalid coordinate
- incomplete telemetry
- conflicting metadata
- low-confidence inferred value

Quality warnings should not automatically invalidate a flight unless a minimum required field is absent.

---

## 15. Provenance Model

For important data, store provenance.

Conceptual structure:

```text
Provenance
├── source_file_id
├── source_format
├── source_field
├── source_value
├── normalized_value
├── normalized_unit
├── derivation_type
├── calculation_method
├── parser_version
└── created_at
```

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

A source file may be processed again using a newer parser.

The original source remains unchanged.

Each processing run should record:
- parser version
- processing timestamp
- status
- errors/warnings
- resulting normalized dataset version

The system should be able to determine which parser version produced a displayed result.

---

## 18. Idempotency

Uploading the exact same source file twice should not create unexplained duplicate flight records.

The SHA-256 checksum should help detect identical files.

Duplicate handling should be explicit:
- identify existing source
- offer reuse/reprocess where appropriate
- retain audit history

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
