# 0013: Compliance checklist

## Context

PROJECT_SPEC.md §6 and §7: compliance is a structured layer with a source,
an effective date and an operator verification; the system signals and the
operator decides. SECURITY.md §21, §23: never claim an operation is legal,
never invent rules. The research is in
docs/research/compliance-italie-toscane-eu.md; evidence is a document
(ADR 0012).

## Decision

### 1. The register is data in the repository

`backend/app/compliance/rules.py` holds the rules: id, jurisdiction (EU,
ISO 3166-1 or -2), track (aviation, plant protection, records), what the
source requires in plain words, source and URL, status (in force, or
awaiting its implementing act), date last checked, which kinds of work it
covers, which document kinds can serve as evidence, and whether it only
applies outside the country of UAS registration. It is reviewed like code
and changes with a commit, so every change has an author and a date.

A rule's content hash covers everything except the check date. A
verification stores the hash; if the rule's text or scope changes later,
the verification shows as "source changed since verified" and the item is
open again. Re-checking a source without change keeps verifications valid.

### 2. Three inputs select the rules

- where the land is: `properties.location_code` ("IT", "IT-52", "IT-BZ");
- the kind of work: `jobs.work_type` (reconnaissance, spreading, spraying
  plant protection products, other spraying);
- where the operator is registered: `organizations.uas_registration_country`.

A missing input is an open point: without it no rule can be selected, and
an empty list must not read as "nothing to check". A country the register
does not cover yet gets the EU rules only, and that is said on the
checklist and at completion.

### 3. The operator's statements are append-only

`compliance_verifications` (alembic 0021): verified (with a document or a
note), not applicable (with a reason) or reopened. The latest row per job
and rule is the current state; nothing is updated or deleted (SELECT and
INSERT only). Each statement is an audit event that records the rule hash
and the evidence document's SHA-256. A document must be current and belong
to the organization, the job or its customer.

### 4. Wording

The checklist lists what sources require. It never says an operation is
allowed, permitted or legal, and there is no "compliant" state for a job;
the strongest state is "verified by the operator". A test checks the rule
texts for such wording.

### 5. Completion

"Compliance checklist" is a completion check (ADR 0011): open while an
input is missing, a rule is unverified or changed, or the country has no
national rules yet; done when every applicable rule is verified or set
aside, with the counts of each.

## Not done here

- Rules for countries other than Italy (and the Tuscany and South Tyrol
  entries); the research gives the list of open questions.
- Deriving the location from the parcel geometry; it is chosen per property.
- Validity of the evidence document on the flight days is checked by the
  documents check (ADR 0012), not per rule.
- Notifying operators when a rule changes; the change shows on the job.

## Consequences

- The open questions about a place become visible per job, with the source.
- Adding a country is adding entries to the register.
