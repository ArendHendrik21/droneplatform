# 0005: The job-level Application record (EU 2023/564)

## Context

PROJECT_SPEC.md §13a defines a job-level `Application` record that follows
Commission Implementing Regulation (EU) 2023/564: the treatment record a
professional user of plant protection products must keep, electronically
and machine-readably, and must make available to the party they work for.
In the Netherlands the electronic format is enforced by the NVWA from
1 January 2027 (Implementing Regulation (EU) 2025/2203 let Member States
postpone the electronic-format date from 2026 to 2027; NL and BE did).

Most of the fields the regulation requires never appear in a drone export
(FLIGHT_DATA_SPEC.md §13): the authorisation number, the crop and its growth
stage and the parcel reference describe the job, not the flight. Some fields
can be taken from the job's flights (date, start time, treated area,
quantity, equipment), but only as a starting point that the operator
completes and confirms.

The specification leaves several concrete questions open:

1. One record per job, or several?
2. Which of the regulation's three use types are modelled?
3. Where does per-field provenance live, given ARCHITECTURE.md §14's rule
   that there is exactly one provenance structure?
4. How is a mistaken record removed, given that it is a legal record?
5. What goes into the copy for the customer?
6. How are dates derived from flight timestamps?

## Decision

### 1. Several records per job, one per product use

The regulation's Annex is per *use of a product*: product name and
authorisation number, date, dose, location, area, crop. A tank mix of two
products is two uses; a job sprayed over two days is two uses. A job
therefore has zero or more `application_records`, each one product use.
"The job-level Application record" in PROJECT_SPEC.md §13a is read as "the
record kept at job level", not "exactly one row per job".

### 2. Use type A (treatment of surface areas) only, enum ready for B and C

The Annex distinguishes A (surface areas: fields, amenity areas, non-crop
areas, non-permanent greenhouses), B (closed spaces) and C (seeds and plant
reproductive material), each with its own field list. Drone work is type A.
`type_of_use` is an enum with all three values so the column never has to
change, but the API rejects B and C with a 422 until their field lists are
modelled (docs/BACKLOG.md). Nothing is guessed for them.

Type A fields, as columns on `application_records`:

| Annex A item | Columns |
| --- | --- |
| 1. Product name and authorisation number | `product_name`, `authorisation_number` |
| 2. Date and, where relevant, start time | `application_date`, `started_at` |
| 3. Amount of product per hectare, kg or L | `dose_value`, `dose_unit` (`L/ha` or `kg/ha`) |
| 4. Location (IACS unit or Member State alternative) | `parcel_reference` |
| 5. Number of hectares treated | `area_treated_m2` (canonical m², hectares at presentation) |
| 6. Crop (EPPO code where applicable) and growth stage (BBCH where relevant) | `crop_name`, `crop_eppo_code`, `growth_stage_bbch` |

Beyond the regulation, as PROJECT_SPEC.md §13a asks: `applicator_name`,
`equipment`, `quantity_applied_value` + `quantity_applied_unit` (`L` or `kg`).

Dose is stored with an explicit unit rather than converted to an SI rate:
FLIGHT_DATA_SPEC.md §9 says "dosage: explicit unit rather than a bare
number", and the regulation itself states dose per hectare. Area keeps the
platform's canonical m².

### 3. Provenance: extend the canonical table, do not add a second one

ARCHITECTURE.md §14 and FLIGHT_DATA_SPEC.md §15 name the Application record
explicitly as something the canonical provenance schema must cover. The
existing `flight_value_provenance` table is extended rather than copied:

- `flight_id` becomes nullable;
- a nullable `application_record_id` column is added;
- a CHECK constraint requires exactly one of the two to be set.

The ORM class keeps its name (`FlightValueProvenance`): renaming it now
would be the broad unrelated refactor CLAUDE.md asks to avoid. A future
rename to a neutral name is a mechanical change.

Provenance rows for an Application record are append-only in practice:
every change to a field adds a new row; the current provenance of a field
is its newest row. This keeps the history that a legal record needs,
without a separate history table.

Vocabulary (PROJECT_SPEC.md §13a: "derived from flight data, inherited from
the job, or entered by the operator"):

| Origin | `derivation_type` | `source_format` | `source_field` |
| --- | --- | --- | --- |
| Copied from one flight | the flight value's own derivation type (SOURCE or CALCULATED) | the flight's source format, e.g. `dji_kml` | `flight:<flight id>.<field>` |
| Combined from several flights | CALCULATED, with `calculation_method` | `flights` | `flight:<id>.<field>` list, truncated to the column length |
| Entered by the operator | USER_ENTERED | `user_input` | null |

"Inherited from the job" has no concrete case yet: the Job and Property
models carry no crop, parcel reference or product data today. The
vocabulary leaves room for it (`source_format = job`) without inventing a
case.

### 4. Records are voided, never deleted

A treatment record is evidence. A mistaken record is voided
(`voided_at`, `voided_by_user_id`, `void_reason`), stays visible in the job
with its reason, and is left out of the customer copy. There is no DELETE
endpoint. Every create, change, void and export is an audit event
(ARCHITECTURE.md §21).

### 5. The customer copy

Article 4 of 2023/564 requires a professional user working under contract
for another party to give that party access to, or a copy of, the records
"without undue delay". `GET /jobs/{id}/application-records/export` produces
that copy as JSON or CSV (machine-readable, Article 2). It:

- leaves out voided records;
- leaves out `applicator_name` (personal data, same rule as the flight
  export's `pilot_name`: SECURITY.md §22, ADR 0002 decision 5);
- states per field whether it came from flight data or was entered by the
  operator (PROJECT_SPEC.md §15: the report must show which is which);
- shows area in hectares, as the regulation asks, computed from the stored
  m² at export time.
- in the CSV, prefixes text cells that start with `=`, `+`, `-`, `@`, tab
  or carriage return with an apostrophe, so operator-entered text cannot run
  as a spreadsheet formula on the customer's computer (OWASP "CSV
  injection").

Earlier versions of PROJECT_SPEC.md §13a/§14 said the copy is due "within
30 days of application". That was a misreading: the 30 days in Article 3 is
the deadline for transferring a record into electronic format. The specs
are corrected in the same change.

### 6. Dates from flight timestamps

Flight timestamps are stored in UTC. The regulation asks for a date and a
start hour, which mean local time. Prefill converts with a fixed
`Europe/Amsterdam` zone and records that in the provenance
`calculation_method`, so the assumption is visible on every derived date.
This is right for NL, BE, FR, DE, IT and mainland ES, wrong for operators
outside CET/CEST. A per-organization time zone is in docs/BACKLOG.md.
(Update, alembic 0011: the zone is now an organization setting, and each
record stores the zone it was made in - `application_records.time_zone`.)

### 7. Completeness, never legality

Each record response lists the Annex A items that are still empty
(`missing_fields`), plus the two items that are only required "where
relevant" (`check_label_fields`: start time and BBCH stage, required when
the product label states them). The system never states that a record is
compliant or that an operation is legal (CLAUDE.md non-negotiables;
SECURITY.md §21, §23).

## Correction (2026-11-22): a flight's spray rate is not the product dose

The first version prefilled `dose_value` from a flight's dosage when all
flights agreed on a per-hectare value. That was wrong. Annex A item 3 is
the amount of *product* per hectare; a drone measures only liquid. XAG's
"dosage" (4.47 ml/m² = 44.7 L/ha in the real export) and DJI's application
rate are spray liquid - product plus water - per area; 44.7 L/ha of liquid
can carry 1.5 L/ha of product. The product dose comes from the tank mix.

Prefill now never fills `dose_value`/`dose_unit` from flight data and
leaves a note with the reported spray rate. `quantity_applied_value` is
still prefilled from the flights' measured volume, with a note that it is
spray liquid, not product quantity. Whether that field should hold the
liquid or the product quantity is open (docs/BACKLOG.md); the flight page
now labels the flight values "Spray liquid" and "Spray rate (liquid)".

## Consequences

- One new table (`application_records`) with the standard tenant RLS and
  CRUD grants; one additive change to `flight_value_provenance`.
- Prefill only proposes values the flights actually carry. A value missing
  on any of the job's application flights leaves the combined field empty,
  never a partial sum (ARCHITECTURE.md §2.4).
- Use types B and C, a per-organization time zone and inheriting parcel
  references from an official parcel registry are deferred to the backlog.
