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

Customer-facing information must be deliberately selected rather than exposing the complete internal operational dataset. Concretely, the job dossier (§3) is the complete internal source, and any customer-facing view is a selection from it: it may omit detail, but it may never contradict what the internal view shows. See §15 for how this applies to the customer report specifically.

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
- flight(s) — a job may contain more than one flight, of different kinds, flown with different aircraft. A flight is either a `reconnaissance` flight (a survey flight, for example with a Matrice, producing imagery and observations) or an `application` flight (a spray or spread flight, for example with an Agras, producing a track, coverage and application data). See §9 for import and §11 for the normalized model.
- observations (§3a)
- analysis results
- map
- reports
- supporting documents
- application record (§13a)
- invoice
- audit history

The job should provide one clear chronological and operational overview.

The operational story a job tells, where reconnaissance is used, is: reconnaissance → observation → decision → application → report. Both flight kinds sit in the same job so that story can be told from one dossier.

---

## 3a. Observation

An observation is not a text field on a report; it is a domain object with a location, an origin and a signer. See ARCHITECTURE.md §7 for its place among the other domains.

Fields:

- geometry (point or polygon, in the same CRS regime as FLIGHT_DATA_SPEC.md §10)
- observed_at
- category, description, severity
- origin: `system_proposed`, `operator_manual`, `derived_from_analysis`
- status: `proposed`, `accepted`, `amended`, `rejected`
- signed_by, signed_at
- linked source layer (§12a)
- linked follow-up treatment (the flight or application that resulted from it)

Two rules:

1. A system-generated observation enters as a proposal. It becomes part of the dossier only when a user accepts it, and it then carries that user's name. This follows ARCHITECTURE.md §2.8 (human/legal accountability) and SECURITY.md §23.
2. The system measures and reports deviations; it does not diagnose. It must not name a disease, pest or cause. A measured value and a statistical deviation are facts. An explanation is a judgement and requires a signer.

Observations persist across seasons and are queryable per property over time.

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
Operator performs flight(s) (reconnaissance and/or application)
       |
       v
Flight data imported
       |
       v
Data validation + analysis
       |
       +--> Observations (proposed -> accepted/amended/rejected)
       |
       v
Interactive map + structured results
       |
       v
Customer outputs
       |
       +--> report (delivery recorded, §15)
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

A property's field boundary is versioned, not a single fixed geometry: a boundary has a validity period and a source (drawn, imported from KML, imported from an official parcel registry). See ARCHITECTURE.md §7. Any analysis run against a flight always uses the boundary version that was in force on that flight's date, never the current boundary — recalculating an old flight against a newer boundary would silently change historical coverage figures already delivered in a report (§15).

Whether boundaries should be sourced from official registries (e.g. RVO, verzamelaanvraag, fascicolo aziendale) or drawn by hand is open and must be resolved before the boundary editor is built (see "Not validated" note at the end of this document).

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

The quoted area/volume is one leg of the quoted/executed/invoiced comparison described in §18.

---

## 9. Flight Import

The platform must accept supported drone source files.

Initial target:
- DJI KML/KMZ and related exported flight/task data where available
- XAG KML/KMZ and related exported data where available
- DJI Excel task-data reports as an optional enrichment upload, attached to the matching flight rather than creating a separate one (FLIGHT_DATA_SPEC.md §2a)

The system must preserve the original source file.

Every imported flight is assigned a `flight_type` of `reconnaissance` or `application` (§3, §11). This determines what is expected of it: application data (FLIGHT_DATA_SPEC.md §13) and coverage (§13) are only expected on `application` flights, and their absence on a `reconnaissance` flight is not a data-quality warning. Presentation also differs by type (§10).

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
- application information where available (`application` flights only)
- imagery/derived layers where available (`reconnaissance` flights only, §12a)
- data completeness

### Map
- field boundary
- flight route
- coverage (`application` flights)
- imagery layers (`reconnaissance` flights)
- additional available layers

### Aircraft
A job may be flown by several aircraft at once - one pilot per drone, or one pilot flying several from one controller. The operator should see, per aircraft (identified by manufacturer and hardware serial, labelled with the operator's nickname):
- flights, flight time, volume and flown area, with missing values shown as missing
- the source-reported pilot(s)
- flights of different aircraft that overlap in time, and a signal to check the operational authorisation when one pilot is named on overlapping flights of several aircraft

The platform documents multi-aircraft work; it does not control aircraft. See docs/adr/0018-multi-aircraft-jobs.md.

### Data quality
Examples:
- missing field boundary
- incomplete telemetry
- unavailable application rate (only relevant for `application` flights)
- ambiguous source field
- unsupported source element

The interface must clearly distinguish source values from calculated values, and must present `reconnaissance` and `application` flights with the fields relevant to each rather than a single undifferentiated layout.

---

## 11. Normalized Flight Model

Different drone sources must be mapped into a common internal representation.

Conceptually:

```text
Flight
├── flight_type (reconnaissance | application)
├── source
├── source_file
├── aircraft
├── operator
├── timestamps
├── route
├── task
├── field
├── application        # application flights only
├── coverage            # application flights only
├── derived_layers       # reconnaissance flights only, see §12a
└── provenance
```

Not every field is required for every source, and not every field is required for every flight type — see §9.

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

1. Field/property (current boundary version, §5)
2. Flight route
3. Calculated coverage (application flights)

Later layers may include:

- imagery and derived layers from reconnaissance flights (§12a): orthomosaic, elevation model, vegetation index
- observations (§3a), plotted at their location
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

## 12a. Imagery and Derived Layers

Reconnaissance flights (§9, §11) produce imagery that must be processed into georeferenced layers, stored, and shown on the same map as application data.

A `ProcessedLayer` has: kind (orthomosaic, elevation model, index such as NDVI, application track, coverage polygon), raster or geometry reference, captured_at, source flight, processing engine and version, parameters. See ARCHITECTURE.md's imagery-processing section for the pipeline.

Processing runs in-house and self-hosted; importing an existing orthomosaic produced elsewhere must also be supported, so an operator already using other software keeps their existing work. Processing is a pluggable step with in-house processing as the default.

Observations (§3a) may be linked to the derived layer they were identified from.

---

## 13. Coverage Analysis

Where source data permits, the system should calculate useful coverage information for `application` flights.

Potential outputs:

- total field area
- flown area
- covered area
- percentage covered
- uncovered area
- overlap where calculable

Every calculation must state its methodology/version in provenance, and must use the field boundary version that was in force on the flight date (§5).

The system must not imply precision greater than the source data supports.

---

## 13a. Application Record

`FLIGHT_DATA_SPEC.md` §13 describes what an individual flight's source file reports about the application. That is not the same as the legally required treatment record: most of the fields the law requires never appear in a drone export, because they describe the job rather than the flight.

The job-level `Application` record follows Commission Implementing Regulation (EU) 2023/564, which supplements Article 67 of Regulation (EC) No 1107/2009 and, from 1 January 2026, requires a professional user to record:

- type of use
- product name and authorisation number
- dose
- size of the area treated
- crop and growth stage (BBCH) where applicable
- start time of the treatment
- parcel reference

Additional fields the record needs beyond the regulation: applicator, equipment, quantity actually applied.

Every field carries its own provenance: derived from flight data, inherited from the job, or entered by the operator. The customer report (§15) must show which is which. Do not rename or remove these fields without consulting the regulation.

The record must be kept electronically in a machine-readable format (Article 2). Records not created in that format directly must be transferred into it within 30 days of the use (Article 3). Implementing Regulation (EU) 2025/2203 let Member States postpone the electronic format to 1 January 2027; the Netherlands and Belgium did, and the NVWA enforces it from that date. A professional user working under contract for another party must give that party access to or a copy of the records without undue delay (Article 4) — this is the legal obligation behind the customer export in §14. The 30 days in Article 3 are not a delivery deadline to the customer.

The record is one or more `ApplicationRecord` rows per job, one per use of one product; only Annex part A (treatment of surface areas) is modelled. See docs/adr/0005-application-record.md for the decisions behind the model, prefill from flight data, voiding and the customer copy.

Note: in the Netherlands and Belgium, drones may not currently apply plant protection products. The record is built now because the model must be right before the market opens, and because the same structure serves fertiliser and seeding work, which is already permitted.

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

The application record (§13a) delivered here is also the copy a contractor is legally obliged to give the customer without undue delay (Article 4 of Regulation (EU) 2023/564).

---

## 15. Customer Report

A report is one of two views generated from the job dossier (§3), which is the complete internal source. The other view is the internal overview, which shows the operator everything, including deviations that reflect badly on the work. The customer report contains the same underlying findings, selected and phrased for the grower.

**Binding rule: the customer report may contain less detail than the internal view, but may never contradict it.** Omitting is allowed; distorting is not. What the operator chooses not to share is recorded as a choice, not silently dropped — consistent with §23 (skipped is not completed).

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
- when several aircraft flew the job: per aircraft its name, type and serial, flights, duration and volume (docs/adr/0018-multi-aircraft-jobs.md); pilot names stay internal

### Field
- field area
- boundary/map

### Coverage
- covered area
- coverage percentage
- relevant map

### Observations
- accepted observations relevant to the customer, phrased as findings and recommendations rather than raw deviation data (§3a)

### Application
Only when supported by source data (§13a):
- product
- dosage
- application volume
- other available metrics

### Data quality
- limitations
- unavailable measurements
- relevant notes

The report must never silently fabricate missing information.

**Sending a report is a recorded event, not just a generated file.** A `ReportDelivery` records: the frozen report version, sent_at, recipient, channel, link, link expiry, opened_at. A sent report is immutable — a correction is a new version with a new delivery, and both remain visible. Links follow the signed-URL rules in SECURITY.md §12. This is what makes delivery of the record copy in §13a provable.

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

The invoiced area/volume is one leg of the quoted/executed/invoiced comparison described in §18. Whether invoicing is based on the quoted area or the actually flown area is open (see "Not validated" note at the end of this document).

---

## 18. Job Completion

A job should have an explicit completion state.

The job view shows quoted, executed and invoiced area (and, where relevant, intended versus actually applied volume) side by side, and flags any difference between them. This three-way comparison is the core value of holding quote, flight result and invoice in one dossier — it is where disputes between contractor and grower arise, and no combination of separate manufacturer software, a word processor and an accounting package can produce it.

Before completion, the system may identify:
- missing flight data
- incomplete report
- missing documents
- unresolved compliance checks
- missing invoice
- an unexplained difference between quoted, executed and invoiced area/volume

An unexplained difference is a completion warning, not a blocker. The operator can explicitly override/complete where business rules permit, but the system should make missing or inconsistent information visible.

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

**Portability is a product promise, not only a GDPR obligation.** SECURITY.md §22 covers GDPR data-subject export, which is narrower than what is needed here: an organization must be able to export its complete dossier — raw source files, derived layers, observations, reports, quotes, invoices, audit history — in open formats, at any time, without assistance. Regulation (EU) 2023/2854 (the Data Act) requires this in substance: providers of data processing services must remove contractual and technical barriers to switching, allow termination on at most two months' notice, and ensure secure and timely data transfer, with switching charges (including data egress charges) gone by 12 January 2027. Treat full-dossier export as a feature to build and state, not a clause to bury.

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

The first vertical slice may treat every imported flight as `flight_type = application` (§9, §11); `reconnaissance` flights, observations (§3a) and imagery processing (§12a) build outward afterward, within the same architecture.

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
- Observations and reconnaissance/imagery processing

---

## 25. Product Success Criteria

The product should eventually allow an operator to:

1. Register a job quickly.
2. See useful pre-flight information.
3. Perform the flight(s), reconnaissance and/or application.
4. Import flight data with minimal manual work.
5. Understand the flight through a clear interactive map.
6. Know which data is measured, calculated or unavailable.
7. Export the information a customer actually needs, without undue delay as the law requires.
8. Keep all source files and documents attached to the job.
9. Generate commercial/legal paperwork from the same job record.
10. Maintain an auditable history without duplicating work.
11. Compare what was quoted, executed and invoiced without leaving the job.
12. Export the organization's complete dossier at any time, without assistance.

The system should make the operator's workflow simpler, not create another administrative burden.

---

## Not validated

The following points, referenced above, are reasoning rather than observation and are not yet confirmed with real operators or growers. Do not build further assumptions on top of them without checking first.

1. What a grower accepts as proof, and in what form they want the report (§15) delivered.
2. Whether operators actually fly reconnaissance before application, or go straight to treatment (§3, §9). Determines whether reconnaissance is the main product or a premium feature.
3. Whether property boundaries come from official registries or are drawn by hand (§5).
4. Whether invoicing is based on quoted or actually flown area (§17, §18).
5. Which file formats and metadata the reconnaissance side actually produces (§12a).