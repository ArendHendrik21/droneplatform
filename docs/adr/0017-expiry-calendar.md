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

- A calendar subscription link per user (alembic 0023, `calendar_feeds`):
  the calendar app fetches `/cal/<token>/documents.ics` by itself, so a
  new or renewed document reaches the calendar without the operator doing
  anything. One all-day event per document on its last valid day, with
  reminders 30 and 7 days before.
- A calendar app cannot sign in, so this is the one link without an expiry.
  SECURITY.md §12 now names it as an exception with limits: a 256-bit
  random token of which only the SHA-256 is stored (resolved through a
  SECURITY DEFINER function, as share links are, ADR 0008); shown once; at
  most one active link per user; replace or revoke at any time; creation
  and revocation audited; fetches counted on the link instead of one audit
  event per fetch, because calendar apps fetch many times a day; content
  limited to kind, title, issuer, reference and end date of the
  organization's own documents. A revoked link answers 410.
- `GET /documents/calendar.ics` stays as a one-off download with the
  operator's sign-in, for whoever cannot or will not subscribe.
- Google Calendar refreshes subscriptions on its own schedule (a day or
  more); Apple Calendar and Outlook let the user set it. The page says so.
  The link only works once the platform runs on an address the calendar
  service can reach; locally, Google cannot fetch it.
- The UID follows the first version of a document and SEQUENCE counts the
  versions, so a renewal moves the event instead of adding a second one.
- A document without an end date is not in the file; nothing is guessed.
  The event text says the date is as recorded in the platform and that the
  document itself is what counts.
- Completion check "documents": when a job has no flight days yet but has a
  planned date, documents are checked against that date. A permit or
  insurance that runs out before the planned work is an open point, and so
  shows in the attention block for that job, before anyone flies. Once
  flights exist, the flight days count as before.

## Not done here

- Writing events straight into Google or Microsoft calendars through an
  account connection (OAuth). Instant, but needs a Google Cloud project with
  Google's verification for calendar access, a Microsoft app registration,
  the platform online on its own domain, and stored per-user tokens that can
  write to someone's calendar. Apple Calendar has no such connection, so the
  subscription link is needed anyway. Planned for the Christmas holiday.
- E-mail or push reminders sent by the platform.
- Documents attached to customers or jobs in the calendar file.
- Planned job dates in the calendar.
