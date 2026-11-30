# 0011: Job completion

## Context

PROJECT_SPEC.md §18: a job has an explicit completion state. Before
completing, the system may show missing flight data, an incomplete report,
missing documents, unresolved compliance checks, a missing invoice and an
unexplained difference between quoted, executed and invoiced area. Those are
warnings, not blockers: the operator can complete anyway, but missing or
inconsistent information must be visible. §23: a skipped step is recorded as
skipped, never as completed.

## Decision

### 1. Checks

`GET /jobs/{id}/completion` evaluates the dossier as it is now. Each check is
`done`, `skipped` (a recorded choice, e.g. no quote with a reason), `open`
(a warning) or `not_applicable`:

| Check | Open when |
|---|---|
| Flight data | no flights, or a source file failed or is still processing |
| Application record | application flights but no (non-voided) record |
| Observations | observations still proposed |
| Customer report | no ready report, or not delivered (or delivery revoked) |
| Quote | sent without answer, declined, draft, or none and no skip recorded |
| Invoice | draft only, or none (issued but unpaid counts as done) |
| Quoted / executed / invoiced | a difference over 2% (ADR 0010) |

The application record check does not say a record is required: whether one
is needed depends on what was applied, which the platform does not decide
(SECURITY.md §21).

Documents and compliance checks are not in the list: those domains do not
exist yet, and a check the platform cannot do is left out rather than shown
as passed.

### 2. Completing

`POST /jobs/{id}/complete` takes the codes of the open points the operator
accepts and an optional note. If the codes differ from what is open at that
moment (the dossier changed after the page was loaded), the request is
refused with the current open points; the operator looks again. A completion
row (`job_completions`, alembic 0018) records when, by whom, the note and the
open points as they were. `jobs.status` becomes `completed` in the same
transaction.

### 3. Reopening

`POST /jobs/{id}/reopen` needs a reason and fills the `reopened_*` columns of
the current completion row. A later completion is a new row, so the history
shows every completion and reopening.

### 4. Integrity

The application role may insert completion rows and update only the
`reopened_*` columns, never delete; a trigger refuses a second reopen of the
same row; at most one current (not reopened) completion per job. Completing
and reopening are audit events.

A completed job is not locked: reports and invoices have their own freezing
(ADR 0007, 0010), and new information after completion is a reason to reopen,
which is visible.

## Consequences

- The job page ends with a checklist that sums up the dossier, and the
  completion says afterwards what was knowingly left open.
- Adding documents or compliance checks later means adding a check here.
