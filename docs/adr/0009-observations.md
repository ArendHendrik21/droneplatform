# 0009: Observations - located findings, signed, offline-ready

## Context

PROJECT_SPEC.md §3a defines an observation as a domain object with a
location, an origin and a signer, not a text field on a report. Two rules:
a system-generated observation enters as a proposal and becomes part of the
dossier only when a user accepts it, carrying that user's name; and the
system measures and reports deviations but never names a disease, pest or
cause. Observations persist across seasons, per property. TESTING.md §9a
lists what must be enforced in code.

Operators record what they see on the parcel, often where mobile coverage is
poor. Whether that will be a native app or the web app on a tablet is not
decided yet, but the data model and API must not stand in the way of entry
on a device that is offline at the moment of observation.

## Decision

### 1. Model

`observations` (alembic 0016): property (required - an observation belongs
to the parcel, across seasons), job (optional context), geometry (point or
polygon, WGS84), observed_at, category, description, severity, origin,
status, signer and signed_at, review note, and an optional follow-up flight
or application record. Categories describe what was seen (crop condition,
damage, weeds, water, obstacle, other), not a cause.

Constraints in the database: a proposal has no signature and every decided
observation has one; an operator entry is never a proposal; geometry is a
point or (multi)polygon. The application role has no DELETE: a mistake is
rejected or amended, and every change is an audit event.

### 2. Origins and status

- Through the API an observation is always the operator's own: created
  `accepted` and signed by the user who entered it.
- Analysis code creates proposals with `new_proposal()`, which refuses text
  naming a disease, pest or cause (a Dutch/English word-stem list; a false
  alarm only means rephrasing as a measurement). A proposal is reviewed
  through `POST /observations/{id}/review`: accept, amend (with changes) or
  reject; the reviewer becomes the signer.
- Editing a signed observation (`PATCH`) re-signs it in the editor's name
  and marks it `amended`, so it shows it changed after it was first signed.

The signer is stored as a user id. Other members' names are not readable
under the current users RLS (self only), so the UI says "Signed"; showing
the colleague's name needs a members directory, which does not exist yet.

### 3. Offline-ready API

- The id may be generated on the device (`id` in the create request). A
  resend with the same id and content returns the stored observation (200);
  the same id with different content is a conflict (409), never a silent
  overwrite.
- `observed_at` is the device's moment of observation, with its offset;
  `created_at` is when the server received it. A time more than 10 minutes
  in the future is refused.
- A spot more than 1 km from the property's current boundary is refused,
  with the distance in the message: almost always a misplaced click or the
  wrong property.

This is what a native app with local storage and a sync queue needs from
the server; the web form already uses it (an id per entry from
`crypto.randomUUID()`).

### 4. Customer report

The report gets an `observations` section (snapshot schema 2): only
`accepted` and `amended` observations of the job, numbered, with the same
numbers on the PDF map. Proposals and rejected observations never appear.
The operator can leave the section out like any other.

### 5. Not done here

- Linking an observation to a processed imagery layer: the `ProcessedLayer`
  domain (ARCHITECTURE.md §10a) does not exist yet.
- Photos with an observation: needs storage and upload limits for images.
- A native app or offline web storage: see §3 for what is ready.

## Consequences

- The dossier can tell the story reconnaissance -> observation -> decision
  -> application -> report (PROJECT_SPEC.md §3).
- History per property spans seasons: `GET /properties/{id}/observations`
  with optional time window.
- Nothing the system proposes reaches a customer without a human signature.
