# 0017: Reminders before documents expire

## Context

docs/BACKLOG.md "Documents": reminders before expiry. The attention block
(ADR 0015) already shows permits, registrations, certificates and insurance
that expire within 30 days, but only when the operator opens the app. The
completion check (ADR 0012) compares documents with flight days, so a permit
that runs out before planned work showed up only after flying.

The platform does not send e-mail yet (BACKLOG "E-mail sending"), and
PROJECT_SPEC.md §19 leaves notifications for later.

## Decision

- `GET /documents/calendar.ics`: the organization's current documents of the
  validity kinds that have a recorded end date, as an iCalendar file. One
  all-day event per document on its last valid day, with reminders 30 and 7
  days before. The operator imports it into their own calendar, which does
  the reminding on their phone.
- Downloaded with the operator's own sign-in. There is no subscription URL:
  a feed URL would have to work without sign-in for as long as it exists,
  which SECURITY.md §12 rules out for private data. The cost is that the
  operator imports the file again after adding or renewing a document; the
  page says so.
- The event UID follows the first version of a document and SEQUENCE counts
  the versions, so a calendar that honours UIDs moves the event on a renewal
  instead of adding a second one.
- A document without an end date is not in the file; nothing is guessed.
  The event text says the date is as recorded in the platform and that the
  document itself is what counts.
- Completion check "documents": when a job has no flight days yet but has a
  planned date, documents are checked against that date. A permit or
  insurance that runs out before the planned work is an open point, and so
  shows in the attention block for that job, before anyone flies. Once
  flights exist, the flight days count as before.

## Not done here

- E-mail or push reminders sent by the platform.
- Documents attached to customers or jobs in the calendar file.
- Planned job dates in the calendar.
