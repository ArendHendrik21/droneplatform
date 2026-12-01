# 0007: Customer report - a frozen, versioned view of the job dossier

## Context

PROJECT_SPEC.md §15 describes the customer report: a view of the job
dossier selected and phrased for the grower. It may leave things out, but it
may never contradict the internal view, and what the operator leaves out is
recorded, not dropped. ARCHITECTURE.md §23 adds that the report is generated
from persisted data without hidden recalculation, and that a delivered
report is immutable.

Everything the report needs already exists: the job and its customer and
property, the flights, the parcel coverage (ADR 0006), and the Article 4
customer copy of the treatment records (ADR 0005). Missing was the report
itself.

Open questions:

1. What is "the report": a file, or data?
2. How is "never contradict" made to hold?
3. Which PDF library?
4. What may the operator leave out, and how is that shown?
5. Language?
6. What is in the data quality section?

## Decision

### 1. A versioned row with a frozen snapshot; the PDF is rendered from it

`customer_reports` (alembic 0014) holds one row per report version of a job.
The row stores a JSON **snapshot** of every value the report shows, taken at
generation time, plus the stored PDF's key, size and SHA-256. The PDF is
rendered from the snapshot alone (`app/reports/pdf.py`, no database access),
and the web preview reads the same snapshot, so the PDF and the preview can
never disagree.

A ready report is frozen: a database trigger refuses any UPDATE of a row
that already has a snapshot, and the application role has no DELETE grant.
A correction is a new version. Versions are numbered per job; the job row is
locked while the next number is chosen.

Generation is a `ProcessingRun` (task_type `report_generate`) run by the
Celery worker (ARCHITECTURE.md §17). The task writes the snapshot, the PDF
reference and status `ready` in one final transaction, so a failure leaves a
`failed` row without a snapshot, never a half-written one that looks ready.

### 2. Same code as the job page, no logic of its own

The snapshot builder (`app/reports/snapshot.py`) calls the same functions
the internal views use: `compute_job_parcel_coverage` for coverage,
`build_export_json` (the Article 4 copy) for the treatment records, and the
stored Flight values for flights. The API test compares the report's
coverage figures with `GET /jobs/{id}/parcel-coverage`.

A value that is not available is `null` in the snapshot and "niet
beschikbaar" (or "niet ingevuld" for an empty record field) in the PDF,
never zero. Totals say over how many flights they were taken when some
flights lack the value.

DJI task files carry the flight time only in the file name, in a time zone
the file does not state. The report shows that time, marked with an
asterisk and a footnote, and labels the job date "volgens bestandsnaam van
de drone" - the same way the job page shows it.

### 3. ReportLab, vector map, no background tiles

ReportLab is pure Python with wheels for Windows, macOS and Linux; it needs
no system libraries (WeasyPrint needs Pango/GTK, which is awkward on the
Windows development setup). Rendering uses ReportLab's invariant mode, so
the same snapshot always gives the same bytes.

The map is drawn as vectors from the snapshot's GeoJSON, projected to the
parcel's UTM zone (true shape, true scale bar). There is no background map:
fetching tiles from the worker would add a network dependency and the tile
provider's licence terms to every report, and the report's claim is about
the parcel and the treated area.

### 4. Sections the operator may leave out are stated in the report

The operator may leave out the sections flights, field, coverage,
application and data quality (`ReportSection`). The job header is always
there. A left-out section is not computed into the snapshot, and the report
says which sections were left out ("Op verzoek van de uitvoerder niet in dit
rapport opgenomen: ..."). The operator's reason is stored on the report row
for the internal record, and is not printed.

An optional operator note is printed under its own heading and marked as the
operator's own words, so it is never mistaken for a calculated finding.

Observations (PROJECT_SPEC.md §3a) have no section yet: that domain does not
exist. When it does, accepted observations become a new section.

### 5. The report is in Dutch

*Superseded in part by docs/adr/0020-report-languages.md: a report version
can now be in Dutch, English, Italian or German; Dutch stays the default.*

The first market is the Netherlands and Belgium (Flanders), and the reader
is the grower. The application UI stays English for now. Report texts are
written into the snapshot at generation time, so changing a translation
later never changes what an existing report said.

### 6. Data quality: one line per kind of limitation

The section lists, in Dutch: missing flights, why coverage could not be
calculated, coverage warnings (ADR 0006), incomplete treatment records,
and flight quality warnings grouped per kind ("Alle vluchten: ...",
"2 van 3 vluchten: ..."). Warnings about the drone's own field boundary and
the per-flight coverage percentage derived from it are left out: the report
does not show those figures, its coverage is against the registered parcel.
The job page still shows every warning.

The report ends with a fixed statement that it records and calculates
values and is not a statement of legal compliance (SECURITY.md §21).

## Not done here

- **ReportDelivery** (PROJECT_SPEC.md §15): recording that a version was
  sent, to whom, by which channel, with a signed link and its expiry. The
  report version it needs now exists; delivery is the next step.
- **Boundary version on the flight date**: parcel coverage uses the
  property's current boundary (ADR 0006). The snapshot records which
  boundary version was used, so a later boundary change does not alter an
  existing report.
- **Customer portal access** (PROJECT_SPEC.md §20).

## Consequences

- A generated report can be shown, downloaded and checked (SHA-256) at any
  later time with the content it had when it was made.
- The operator decides what the customer sees, and the customer can see
  that something was left out.
- The PDF depends only on the snapshot, so it can be re-rendered for
  checking without touching current job data.
