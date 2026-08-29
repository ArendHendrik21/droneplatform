# 0002: Multi-source Flight, XLSX enrichment, and source-reported pilot data

## Context

`docs/research/dji-agras-bronformaten.md` (August 2026) established that a real
DJI Agras flight is not one export file: the Agras Management Platform
produces an obligatory KML (route/geometry) and an optional separate Excel
"Team Task Data Report" (`flight record` sheet) carrying mission-level fields
the KML never contains at all — pilot name, battery serial number, task type,
a combined start/end time string. Today's schema does not allow this: `Flight`
declares `source_file_id` as a **unique** foreign key, enforcing exactly one
`FlightSourceFile` per `Flight` at the database level, and the whole
processing pipeline (`app/processing/tasks.py`) is built around "one uploaded
file → one parse → one Flight."

This ADR covers three related, approved changes (implementation-impact review
in the project conversation, decisions 1–5): the `Flight`↔`FlightSourceFile`
relationship redesign, XLSX as a second, structurally different upload format,
and storing source-reported pilot identity as personal data.

## Decision 1: `flight_source_links` replaces the unique FK

`Flight.source_file_id` (unique) is removed. A new table,
`flight_source_links`, is the sole record of which source file(s) produced or
enriched a `Flight`:

```
flight_source_links
  id, organization_id (RLS), created_at, updated_at
  source_file_id      FK flight_source_files.id, CASCADE, NOT NULL
  flight_id           FK flights.id, CASCADE, NULLABLE   -- null until resolved
  role                'primary' | 'enrichment'
  source_row_index    INTEGER NOT NULL, default -1        -- -1 = whole file (primary);
                                                            --  >=0 = row within an
                                                            --  enrichment file
  match_status        'matched' | 'ambiguous' | 'unmatched'
  match_method         e.g. "primary_upload", "time_window", "manual"
  match_candidate_flight_ids  JSONB, nullable  -- populated only when ambiguous
  raw_row_data         JSONB, nullable          -- the enrichment row's raw columns,
                                                  -- so a later manual match never
                                                  -- needs to re-open the source file
  matched_by_user_id   FK users.id, nullable     -- set only for a manual match
  processing_run_id    FK processing_runs.id, SET NULL, nullable
  UNIQUE(source_file_id, source_row_index)
```

### Why a row-granular link table, not a simple file↔flight join

The Excel fixture (`fixtures/dji-agras/agms_flight_record.xlsx`) is a
**multi-row report**: six rows describing six separate flights across two
aircraft and two pilots, in one file. A naive `unique(source_file_id)` join
table — "one enrichment file attaches to one flight" — does not match this;
one enrichment file must be able to resolve to *many* flights, one per row,
while a KML (which parses to exactly one `ParsedFlightData`) must still
resolve to *at most one* flight. `source_row_index` (`-1` sentinel for
whole-file primary sources) makes both cases the same table with the same
uniqueness rule, and gives every row-or-file a single place to record its own
resolution outcome independent of its siblings.

### Why matching state lives here, not on `ProcessingRun`

`ProcessingRun` (ARCHITECTURE.md §17) is a generic, cross-domain entity shared
by every task type; a `flight_processing_stage` value must stay exhaustively
mapped to `RUNNING | SUCCEEDED | FAILED` (FLIGHT_DATA_SPEC.md §4). An
unresolved enrichment row is not a processing error — the file parsed fine —
so encoding "2 of 6 rows are ambiguous" as run-level state would either
overload `FAILED` with a meaning it doesn't have, or require inventing a new
top-level `ProcessingRunStatus` value that every other task type would then
have to account for. Keeping resolution state on `flight_source_links`
instead avoids both: the `ProcessingRun` for an enrichment file can still
report a simple, honest outcome ("some rows need attention" →
`MATCHING_FAILED`, one new stage, still mapping cleanly to `FAILED` per the
existing `*_FAILED` convention), while the actual per-row detail — which rows
matched, which didn't, and to what candidates — lives where it can be queried,
re-attempted, and manually resolved independently per row.

## Decision 2: deterministic matching, explicit ambiguity, no silent merge

Matching an enrichment row to a candidate `Flight` uses exactly one automatic
signal: **time-window containment**. The row's parsed start/end timestamps
(from `Flight time`) are compared against each candidate flight's
`started_at`/`ended_at` in the same `job_id`, with a 60-second tolerance
(`app/flights/normalization/matching.py`). A flight already claimed by an
earlier row in the same processing pass is excluded from later rows'
candidates, so one file cannot double-assign two rows to the same flight.

**Aircraft-nickname matching was considered and rejected as a refinement
signal.** The Excel `Aircraft name` column (e.g. `T50-01`) is a nickname; nothing
in the KML `ExtendedData` vocabulary this codebase parses (`DroneModel`,
`DroneSN`, ...) is proven to carry the same nickname — the research document
only established the nickname concept from the Excel/Cloud-API layers, never
a KML-side counterpart. Using it to narrow ambiguous matches would compare
two fields with no established correspondence, which is exactly the kind of
invented linkage `ARCHITECTURE.md` §2.4 and `SECURITY.md` §2 rule out. It is
still captured (as raw data, in `source_specific_data`) for display and future
verification, just not used as a matching key.

**Assumption, flagged explicitly:** the Excel `Flight time` column carries no
timezone indicator at all in the source. This parser treats it as UTC — the
same assumption the KML parser already makes for `gx:Track` `<when>` values —
purely so the two can be compared on the same axis for matching. This is an
assumption, not a verified fact from the research document, and is called out
here so it is not mistaken for one later.

Outcomes:
- **Exactly one time-window candidate** → automatic match (`match_status =
  matched`, `match_method = "time_window"`); fields are merged into the
  `Flight` (below).
- **Zero candidates** → `match_status = unmatched`. Not an error — the KML
  for this flight may not exist yet, or the tolerance genuinely excludes it.
- **More than one candidate** → `match_status = ambiguous`, with every
  candidate's id recorded in `match_candidate_flight_ids`. Nothing is merged.

Any row not `matched` causes the enclosing `ProcessingRun` to end in a new
stage, `MATCHING_FAILED` (→ `status = FAILED`, consistent with the existing
`*_FAILED` → `FAILED` stage-mapping rule), with a structured per-row report in
`error`. Rows that **did** resolve are still committed — one row's ambiguity
must not discard another row's confident match.

### Manual resolution

`POST /api/v1/flights/source-files/{source_file_id}/rows/{row_index}/attach`
lets an operator resolve an `ambiguous` or `unmatched` row explicitly by
choosing the target `Flight`. It merges the row's already-stored
`raw_row_data` synchronously (no source-file re-download/re-parse needed) and
records `match_method = "manual"` with `matched_by_user_id`. A later automatic
reprocess of the same source file skips rows already resolved manually,
so it can never silently override an operator's decision.

## Decision 3: enrichment merge is additive, never overwrites primary data

`app/flights/normalization/service.py` gains `merge_enrichment_row()`,
distinct from `normalize_flight()`. Precedence rule: **an enrichment field
fills a gap; it never overwrites a value the primary (KML) source already
established.** `pilot_name` and `task_type` are set only if currently `NULL`;
timing fields likewise. Battery serial number, aircraft nickname, and the raw
row are always written into `source_specific_data["dji_xlsx"]`, since there is
no primary-source value they could conflict with. Every merged field gets its
own `FlightValueProvenance` row with `source_file_id` pointing at the *enrichment*
file and `source_format = "dji_xlsx"` — provenance already supports multiple
source files per flight without any schema change, since it was always keyed
by `source_file_id` per field, not per flight.

Coverage/geometry fields are never touched by an enrichment merge; only the
primary (KML) parse computes them. A parsed Excel duration
(`Flight duration(min:sec)`) is used only as a cross-check against the
already-calculated `duration_seconds` (a `duration_mismatch` quality warning
beyond a small tolerance) — not stored as its own column, since introducing a
parallel "source-reported duration" field wasn't judged to justify a new
column yet (a JSONB entry already carries the raw value for anyone who needs
it).

## Decision 4: XLSX is a second, structurally different untrusted format

XLSX is a ZIP container (SECURITY.md §10 applies) that cannot be
distinguished from KMZ by the first bytes alone (both start `PK\x03\x04`) —
routing between the two upload types is by extension, with content-sniffing
still required as defense-in-depth (reject a `.xlsx` upload whose body isn't
actually a ZIP). `app/flights/parsers/security.py` gains
`safe_open_xlsx_workbook()`: the same category of guard as
`safe_extract_kml_from_kmz()` (path traversal, entry count, total
uncompressed size, compression-ratio zip-bomb guard — separate, smaller
limits: 100 MB / 200 entries / 300:1), applied to the archive *before*
`openpyxl` ever opens it, plus an explicit rejection of any workbook carrying
a VBA project (macro-enabled content is never expected from a DJI export and
is refused outright rather than silently stripped).

A new `EnrichmentFileParser` interface (`parsers/base.py`) sits alongside the
existing `FlightParser`: it returns `ParsedEnrichmentData` (a list of
`EnrichmentRow`, one per spreadsheet row) rather than a single
`ParsedFlightData`, matching the one-file-many-flights reality established
above. `DJIExcelParser` (`parsers/dji/excel_parser.py`) is the only
implementation — no XAG Excel format is documented or fixture-backed
anywhere in the research, so none is invented.

## Decision 5: source-reported pilot name is personal data, stored deliberately

`Flight.pilot_name` is a new nullable column, populated only from an
enrichment merge (`Pliot Name` in the Excel schema — DJI's own typo, not
corrected on read) with `derivation_type = SOURCE` provenance. It is
distinct from any *internal application user* — this codebase has no
`operator_id` column on `Flight` today (`FLIGHT_DATA_SPEC.md` §7's conceptual
`ownership.operator_id` was never implemented), so there is nothing to
conflate it with.

Exposure is deliberately asymmetric:
- `GET /flights/{id}` (internal, authenticated, org-scoped) includes
  `pilot_name` — this is the operator's own operational record about their
  own pilot, protected by the same RLS/auth as everything else on the flight.
- `GET /flights/{id}/export` (the customer-facing structured export,
  explicitly documented as such in its own docstring) **excludes**
  `pilot_name` entirely. It is not merely nulled in the response — the key is
  absent — so a future field added to the export schema by habit doesn't
  accidentally re-include it.

GDPR treatment (`SECURITY.md` §22 updated): `pilot_name` is personal data
under the same regime as customer contacts. Erasure anonymizes the column in
place (set to `NULL`, matching the existing audit-log-anonymization pattern)
rather than deleting the `Flight` row, since the row's operational content
(coverage, route, timing) has independent retention value. `FlightValueProvenance`
rows carrying the raw pilot name in `source_value` are anonymized alongside it
on the same erasure request — provenance is append-only by design ("a
correction is a new row, not an edit"), but an erasure request is not a
correction of the recorded value, it is a legal requirement to remove personal
data, and anonymizing a provenance row's `source_value` in place is the same
pattern already used for the append-only audit log.

## Decision 6: `DJI_XLSX` source format; no `XAG_XLSX`

`SourceFormat` gains exactly one new value, `dji_xlsx`. No XAG counterpart is
added — `docs/research/dji-agras-bronformaten.md` §6.4 explicitly lists the
XAG KML export workflow as unresearched, and no XAG Excel schema was ever
examined or fixture-backed. Adding `xag_xlsx` now would be exactly the kind of
speculative, unverified field the project's own rules forbid.

## Explicitly deferred / not done here

- **Filename-derived flight date is not implemented.** The repository's only
  DJI KML fixture (`backend/tests/fixtures/dji/sample_agras_mission.kml`) has
  a descriptive test filename with no date-encoding pattern, and the research
  document never captured a concrete real filename to derive a parsing rule
  from — only that vendors *say* the date is in there somewhere. There is
  nothing here to verify a rule against, so per the approval's own condition
  ("subject to verification") this is skipped rather than guessed. The data
  model already supports it for free (`DerivationType.INFERRED`,
  `source_field = "filename"`) whenever a real sample becomes available.
- **XAG-side `work_time`/duration parsing beyond what already exists** is not
  added — no XAG source (KML or otherwise) in this codebase's fixtures or the
  research document specifies a work-time field the current parser is missing.
- **Cloud API integration** is out of scope entirely (approved decision 8) —
  the field vocabulary in the research document remains reference-only.

## Consequences

- One new table (`flight_source_links`), one new `Flight` column
  (`pilot_name`), one new `SourceFormat` value, two new
  `FlightProcessingStage` values (`MATCHING`, `MATCHING_FAILED`), one new
  endpoint (manual row attach).
- `Flight.source_file_id` no longer exists; every read that used it now joins
  through `flight_source_links WHERE role = 'primary'`.
- The Celery flight-parse task branches on role (primary vs. enrichment)
  early and shares almost nothing else with the enrichment path beyond
  `ProcessingRun` bookkeeping — they produce structurally different
  intermediate data (`ParsedFlightData` vs. `ParsedEnrichmentData`).
- `openpyxl` becomes a new backend dependency.
