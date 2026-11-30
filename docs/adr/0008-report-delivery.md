# 0008: Report delivery - recorded, immutable, with expiring share links

## Context

PROJECT_SPEC.md §15 and ARCHITECTURE.md §23: sending a report is a recorded
event, not just a generated file. A `ReportDelivery` records the frozen
report version, sent_at, recipient, channel, link, link expiry and
opened_at; a delivered version is never changed. SECURITY.md §12: a shared
report link is a short-lived, signed link with an explicit expiry, scoped
to the one report version it was issued for, never permanent or guessable,
with its own audit trail. PROJECT_SPEC.md §13a: this is what makes the
Article 4 copy of the treatment record provably delivered.

ADR 0007 added the frozen report versions. The platform does not send
e-mail (no mail provider is set up), and many operators send documents
through their own e-mail or WhatsApp.

## Decision

### 1. Three channels, one record

- `share_link`: the platform makes a link; the operator sends it through
  any channel of their own. The platform serves the PDF and records every
  opening.
- `pdf_sent_by_operator`: the operator sent the PDF themselves.
- `handed_over`: printed or shown in person.

The last two record a delivery that happened outside the platform, with
the time the operator gives (not in the future, not before the version was
generated). All three store the report version and the PDF's SHA-256 that
was delivered.

E-mail sending by the platform is not built: it needs a mail provider,
sender domain setup (SPF/DKIM) and bounce handling. When it is added it is
a fourth channel on the same record.

### 2. Immutable by grants, not only by API

`report_deliveries` (alembic 0015): the application role may INSERT and
SELECT, and UPDATE only `opened_at`, `last_opened_at`, `open_count`,
`revoked_at` and `revoked_by_user_id` (column-level grants). Recipient,
channel, sent_at, version and checksum cannot be changed, and nothing can
be deleted. A test asserts the database refuses both.

### 3. The share link is a random token, stored only as a hash

The link is `<PUBLIC_APP_URL>/r/<token>`, with a 256-bit random token
(`secrets.token_urlsafe(32)`). Only its SHA-256 is stored, in
`report_link_tokens`; the token is returned once when the link is created
and cannot be shown again (a new link is a new delivery). The link expires
after 1-30 days (default 14) and can be revoked; the delivery record stays.

This is not an S3 pre-signed URL: those cannot be revoked, carry the
storage host in the link, and expire after at most 7 days. A server-checked
token gives expiry, revocation, per-opening audit and the same short link
whatever the storage backend.

### 4. Opening a link without a login, without bypassing RLS

Opening a link has no user and so no organization context. The token's
organization is resolved by `resolve_report_link(token_sha256)`, a
`SECURITY DEFINER` function that returns at most the one matching row. The
application role can insert into `report_link_tokens` but not read it, so
it cannot list other organizations' links. After resolving, the request
sets the organization context and reads the delivery and report through
normal RLS - the service role is never used (SECURITY.md §5).

The PDF is only served if its SHA-256 still matches the delivered one.
Responses carry `Cache-Control: no-store`, `X-Robots-Tag: noindex` and
`Referrer-Policy: no-referrer`. Expired or revoked links answer 410,
unknown ones 404; the web route `/r/<token>` turns those into a short Dutch
page for the grower.

`PUBLIC_APP_URL` must be https in production (settings validation).

## Consequences

- For each report version the job shows who received it, how, when, and
  whether a link was opened.
- A share link can be stopped at any time; what was delivered cannot be
  rewritten.
- No mail provider is needed now; adding one later adds a channel, not a
  new model.
