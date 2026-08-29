# PROJECT_SPEC.md

## 1. Purpose

This document defines what the drone operations platform must do from a business and product perspective.

The platform is intended for professional agricultural drone operators. It combines operational planning, flight-data processing, geospatial analysis, compliance information, customer reporting and commercial administration in one job dossier.

The central principle is:

> The operator should enter a job once, capture the available operational information once, and turn the resulting data into useful customer-ready outputs without manually rebuilding the same information in multiple systems.

---

## 2. Primary Users

### Operator

The person performing or managing the drone operation.

Needs to:
- register a job
- see relevant pre-flight information
- record/confirm operational details
- upload or synchronize flight data
- inspect the result
- generate customer outputs
- complete administrative paperwork

### Office/Admin

May:
- manage customers
- manage jobs
- manage quotes
- manage invoices
- manage documents
- review flight results

### Customer

May eventually have access to a limited customer portal.

Customer-facing information must be deliberately selected rather than exposing the complete internal operational dataset.

---

## 3. Core Job Dossier

The job is the central business object.

A job can contain:

- customer
- property/field
- requested service
- quote
- pre-flight information
- compliance information
- flight(s)
- analysis results
- map
- reports
- supporting documents
- invoice
- audit history

The job should provide one clear chronological and operational overview.

---

## 4. Main Workflow

```text
Customer / request
       |
       v
Create job
       |
       +--> Quote
       |
       +--> Pre-flight environment
       |
       +--> Compliance/legal information
       |
       v
Operator performs flight
       |
       v
Flight data imported
       |
       v
Data validation + analysis
       |
       v
Interactive map + structured results
       |
       v
Customer outputs
       |
       +--> report
       +--> map/export
       +--> supporting documents
       |
       v
Invoice / completion
```

Each optional workflow stage must have an explicit skip/opt-out action where appropriate.

A skipped stage must be recorded as skipped, not completed.

---

## 5. Job Creation

A new job should capture, where available:

- customer
- customer contact
- service requested
- location/property
- field boundary
- planned date
- operator
- notes
- quote status
- relevant documents

The UI should avoid unnecessary duplication.

If field/property information already exists, it should be reusable.

A property belongs to the operator's organization, not exclusively to one customer. The same property may be referenced by jobs for different customers over time — for example, contracted work, a change in the requesting party, or leased land where the landowner and the paying customer differ (see ARCHITECTURE.md §12).

---

## 6. Pre-Flight Intelligence

Before the operator flies, the system should provide an overview of relevant available information.

Potential categories:

- geographic context
- nearby/overlapping zones
- environmental information
- airspace information
- applicable operational restrictions
- weather information when integrated
- known legal/compliance requirements
- required documents/checks
- missing information that the operator should verify

The system must distinguish:

- confirmed information
- potentially relevant information
- unavailable information
- information requiring operator verification

The platform must not claim that an operation is legal merely because no warning was found.

---

## 7. Compliance and Legal Information

Compliance is a structured information layer, not free-form AI advice.

Each relevant result should show:

- jurisdiction
- rule/source
- effective date
- source/version
- status/result
- explanation
- verification requirement where applicable

The system may flag:

- potential restriction
- required check
- missing authorization
- relevant legal document
- source that should be consulted

It must not invent legislation or independently give definitive legal permission.

---

## 8. Quote

A quote belongs to the job.

It may contain:

- quote number
- customer
- line items
- quantities
- unit prices
- VAT/tax
- total
- validity
- terms
- status
- generated PDF

The quote can be optional where the operator explicitly opts out.

The system must record that the quote was skipped rather than silently assuming it was never relevant.

---

## 9. Flight Import

The platform must accept supported drone source files.

Initial target:
- DJI KML/KMZ and related exported flight/task data where available
- XAG KML/KMZ and related exported data where available
- DJI Excel task-data reports as an optional enrichment upload, attached to the matching flight rather than creating a separate one (FLIGHT_DATA_SPEC.md §2a)

The system must preserve the original source file.

After upload:

```text
Upload
  -> validate
  -> identify source
  -> parse
  -> normalize
  -> validate normalized data
  -> analyze
```

The user should be able to see processing status.

Failed processing must produce a useful error and must not destroy the source file.

Each upload or reprocessing attempt is tracked as its own **ProcessingRun**, distinct from the business **Job** defined in Section 3. A Job may contain several Flights, and each Flight's source file may accumulate multiple ProcessingRuns over time (for example, reprocessing with a newer parser version). See ARCHITECTURE.md §17 and FLIGHT_DATA_SPEC.md §4/§17.

---

## 10. Flight Data Presentation

The operator should be able to inspect:

### Flight overview
- date/time
- duration where available
- area where available/calculated
- route
- aircraft/source information where available
- task information where available
- application information where available
- data completeness

### Map
- field boundary
- flight route
- coverage
- additional available layers

### Data quality
Examples:
- missing field boundary
- incomplete telemetry
- unavailable application rate
- ambiguous source field
- unsupported source element

The interface must clearly distinguish source values from calculated values.

---

## 11. Normalized Flight Model

Different drone sources must be mapped into a common internal representation.

Conceptually:

```text
Flight
├── source
├── source_file
├── aircraft
├── operator
├── timestamps
├── route
├── task
├── field
├── application
├── coverage
└── provenance
```

Not every field is required for every source.

---

## 12. Interactive Map

The map is a primary output.

It should support:

- pan/zoom
- layer visibility
- feature selection
- legend
- map controls
- fitting to job/flight
- clear distinction between planned and actual data where applicable

Initial layers:

1. Field/property
2. Flight route
3. Calculated coverage

Later layers may include:

- application rate
- flow
- altitude
- speed
- environmental information
- legal zones
- sensitive areas
- other geospatial sources

The map must not show unavailable data as if it exists.

---

## 13. Coverage Analysis

Where source data permits, the system should calculate useful coverage information.

Potential outputs:

- total field area
- flown area
- covered area
- percentage covered
- uncovered area
- overlap where calculable

Every calculation must state its methodology/version in provenance.

The system must not imply precision greater than the source data supports.

---

## 14. Customer Outputs

The most important customer-facing information should be exportable.

Possible outputs:

- customer report PDF
- map export
- flight summary
- coverage summary
- application summary where supported
- supporting source documents
- structured technical export

The customer report should be generated from structured data already stored in the system.

The same source of truth should power both:
- the web interface
- generated reports

---

## 15. Customer Report

A report may contain:

### Job
- customer
- location
- service
- date

### Flight
- flight date/time
- aircraft/source
- duration where available

### Field
- field area
- boundary/map

### Coverage
- covered area
- coverage percentage
- relevant map

### Application
Only when supported by source data:
- product
- dosage
- application volume
- other available metrics

### Data quality
- limitations
- unavailable measurements
- relevant notes

The report must never silently fabricate missing information.

---

## 16. Documents

Documents can be:
- uploaded
- generated
- attached to a job
- attached to a customer
- versioned where necessary

Examples:
- quote
- invoice
- legal/authorization documents
- customer-provided documents
- flight source files
- reports
- technical exports

---

## 17. Invoice

An invoice belongs to the job/customer and should support:

- invoice number
- date
- customer
- line items
- VAT/tax
- totals
- payment information
- status
- PDF

Invoice generation must use structured data rather than manually composing a PDF outside the system.

---

## 18. Job Completion

A job should have an explicit completion state.

Before completion, the system may identify:
- missing flight data
- incomplete report
- missing documents
- unresolved compliance checks
- missing invoice

The operator can explicitly override/complete where business rules permit, but the system should make missing information visible.

---

## 19. Notifications

Later functionality may include:
- report ready
- processing failed
- document required
- invoice due
- customer communication

Notifications are not required for the first vertical slice.

---

## 20. Customer Portal

A customer portal is a future product capability.

It may allow a customer to:
- view completed jobs
- view maps/reports
- download documents
- view invoices
- access historical work

Customer portal permissions must be strictly separated from operator/admin permissions.

---

## 21. Search and History

The system should eventually support searching:
- customers
- jobs
- fields
- flights
- documents
- invoices

Historical flights should remain associated with their original job/property/customer.

---

## 22. Data Export

Exports should be explicit and traceable.

Possible formats:
- PDF
- GeoJSON
- KML/KMZ where appropriate
- CSV
- structured JSON

Exports should state what data they contain and, where useful, their source/provenance.

---

## 23. Opt-Out Design

Optional process steps must have a clear operator action.

Examples:
- Quote: "Skip quote"
- Pre-flight check: "Not performed / skipped"
- Compliance check: "Not available / operator verification required"

The system should never convert an absent action into a false completed status.

---

## 24. MVP Boundary

The first meaningful product milestone is NOT the complete commercial platform, and it is NOT a disposable prototype either — it is the real production foundation (authentication, multi-tenancy, RLS, migrations, background processing, provenance, audit, tests, CI) built at limited functional scope.

The first vertical slice is:

```text
User authentication (Supabase Auth)
    -> organization resolution
    -> secure flight upload
    -> source file preservation
    -> ProcessingRun created
    -> Redis/Celery processing
    -> DJI/XAG parser architecture (adapter-based)
    -> normalized flight data
    -> PostgreSQL/PostGIS persistence
    -> provenance recorded
    -> interactive map
    -> flight detail page
    -> first structured customer export
    -> audit trail
    -> automated tests
    -> CI
```

Every element of this slice is built production-grade the first time: real multi-tenant isolation (not added later), real Celery/Redis processing (not a synchronous shortcut), real provenance (not a placeholder), real tests and CI (not "add tests after"). The parser architecture targets both DJI and XAG KML/KMZ through the adapter pattern (FLIGHT_DATA_SPEC.md §2), even if only DJI fixtures are exercised end-to-end first.

After this works reliably with real/demo source files, build outward — within the same architecture, not a rewrite — into:
- Job management
- Customer management
- Property management
- Pre-flight intelligence
- Compliance
- Reports
- Quotes
- Invoices
- Documents
- Customer portal

---

## 25. Product Success Criteria

The product should eventually allow an operator to:

1. Register a job quickly.
2. See useful pre-flight information.
3. Perform the flight.
4. Import flight data with minimal manual work.
5. Understand the flight through a clear interactive map.
6. Know which data is measured, calculated or unavailable.
7. Export the information a customer actually needs.
8. Keep all source files and documents attached to the job.
9. Generate commercial/legal paperwork from the same job record.
10. Maintain an auditable history without duplicating work.

The system should make the operator's workflow simpler, not create another administrative burden.
