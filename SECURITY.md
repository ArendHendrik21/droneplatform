# SECURITY.md

## 1. Purpose

This document defines mandatory security requirements for the drone operations platform.

The application will eventually handle:
- customer information
- business information
- flight records
- location/geospatial data
- documents
- invoices
- potentially sensitive operational/compliance information

Security is therefore a product requirement, not a later cleanup task.

---

## 2. Security Principles

1. Deny by default.
2. Authorize on the server.
3. Minimize stored sensitive data.
4. Preserve auditability.
5. Never trust uploaded files.
6. Never trust client-side validation.
7. Never store secrets in source code.
8. Never invent legal/compliance information.
9. Keep dependencies updated.
10. Prefer proven security components over custom implementations.

---

## 3. Authentication

Authentication is initially provided through Supabase Auth.

The backend must validate the authenticated identity before granting protected access.

Do not implement custom password storage unless there is a documented architectural reason.

Support for MFA should be available for appropriate accounts.

Session/token handling must follow the identity provider's secure recommendations.

---

## 4. Authorization

Authentication answers:

> Who are you?

Authorization answers:

> What are you allowed to access?

Every protected API endpoint must enforce authorization.

Authorization must consider:
- organization
- user role
- object ownership
- action permission

Frontend hiding is not authorization.

---

## 5. Multi-Tenant Isolation

Organization data must be isolated.

A user from organization A must never be able to access organization B's:
- customers
- properties
- property boundaries
- jobs
- flights
- flight source files
- processing runs
- processed layers (imagery/orthomosaic/index outputs, ARCHITECTURE.md §10a)
- observations
- documents
- reports
- report deliveries
- quotes
- invoices
- audit records
- compliance configuration
- any other organization-owned business data

even if the user manually constructs an API request or substitutes another organization's object ID into an otherwise valid, authenticated request.

Isolation is enforced in two independent layers, both keyed off a server-resolved `organization_id` that is never taken from client input:
1. **Application-layer authorization** — every query explicitly scoped by `organization_id`, resolved from the validated JWT.
2. **PostgreSQL Row Level Security**, as defense in depth, using a per-request `app.current_org_id` session variable set via `SET LOCAL` within the request's database transaction, with policies that fail closed (deny, not allow-all) if the variable is ever unset.

See ARCHITECTURE.md §13 for the complete, concrete implementation pattern (forced RLS, fail-closed policy predicate, Celery worker reuse of the same mechanism) and §19 for the authentication flow that produces `organization_id`. The backend's database role must never be the Supabase `service_role`, which bypasses RLS, and must not be granted `BYPASSRLS`.

---

## 6. Roles

Initial roles may include:

- owner
- administrator
- operator
- office/staff
- read-only/customer

Permissions should be explicit rather than relying on arbitrary role-name checks throughout the codebase.

---

## 7. Secrets

Never commit:
- passwords
- API keys
- JWT secrets
- database credentials
- service-role keys
- cloud credentials
- private certificates

Use:
- environment variables for local development
- managed secrets/environment configuration in production

Provide `.env.example` with placeholder names only.

Supabase service-role credentials must never be exposed to browser/client code.

---

## 8. File Upload Security

All uploaded files are untrusted.

Controls must include:

- maximum upload size
- allowed file extensions
- content/MIME validation
- safe filename handling
- random storage keys
- antivirus/malware scanning where appropriate
- no execution permissions
- isolated processing where practical

Never trust a filename extension alone.

This applies equally to reconnaissance imagery uploaded for processing (ARCHITECTURE.md §10a): still images are untrusted input like any other upload, subject to the same size, MIME and content validation before they reach the processing engine.

---

## 9. XML/KML Security

KML is XML and may be malicious.

Use a secure XML parser.

Protect against:
- external entity expansion
- entity attacks
- oversized documents
- malformed XML
- resource exhaustion

Do not resolve arbitrary external URLs while parsing uploaded KML.

---

## 10. ZIP/KMZ/XLSX Security

KMZ, XLSX and ZIP files are untrusted archives. XLSX (an OOXML spreadsheet) is a ZIP container like KMZ and is not distinguishable from it by content alone — the same category of guard applies before any XLSX library opens it, plus an explicit rejection of any workbook carrying a VBA project (docs/adr/0002-multi-source-flight-and-xlsx-enrichment.md decision 4).

Protect against:
- path traversal (`../`)
- absolute paths
- symlinks where unsafe
- zip bombs
- excessive extraction size
- excessive file counts
- unexpected executable content

Extraction must occur into a controlled temporary directory.

Never execute extracted content.

---

## 11. Database Security

- Use parameterized queries/ORM mechanisms.
- Never construct SQL by unsafe string concatenation with user input.
- Use least-privilege database credentials.
- Production database access must not be publicly exposed unnecessarily.
- Enable backups.
- Use encrypted connections.
- Use migrations for schema changes.

---

## 12. Object Storage Security

Source files and documents must not be publicly readable by default.

Use:
- private buckets
- authorization checks
- short-lived signed URLs where appropriate

Do not expose permanent public URLs for private customer documents.

A shared customer report link is a specific case of this rule, not an exception to it. A `ReportDelivery` link (ARCHITECTURE.md §23; PROJECT_SPEC.md §15) is a short-lived, signed URL with an explicit expiry, scoped to the one report version it was issued for — never a permanent or guessable public URL, and never the same signed-URL mechanism used for internal operator access without its own expiry and audit trail (§14).

A calendar subscription link for document end dates (docs/adr/0017-expiry-calendar.md) is the one link without an expiry, because a calendar app fetches it on its own schedule and cannot sign in. It is allowed only within these limits: the link carries a random token of at least 256 bits and only its hash is stored; it is shown once; each user has at most one active link and can replace or revoke it at any time; the creation and revocation are audit events and fetches are counted on the link; and the feed contains only the kind, title, issuer, reference and end date of the organization's own permits, registrations, certificates and insurance — never files, customer data or anything from a job. Widening what such a feed contains is a change to this section.

Processed imagery layers (orthomosaics, elevation models, index layers — ARCHITECTURE.md §10a) follow the same private-by-default rule as any other source file or document; they are not made public merely because they are derived rather than uploaded.

---

## 13. Data Integrity

Important source files should have SHA-256 checksums.

The system should preserve:
- original file
- upload timestamp
- uploader
- source relationship
- processing/version history

Do not overwrite original source files during processing.

A `ProcessedLayer` (ARCHITECTURE.md §10a) is derived data, not a source file, but its processing parameters must still be preserved so a result is reproducible and its provenance (ARCHITECTURE.md §14) can be traced back to the reconnaissance flight and images it came from.

---

## 14. Audit Logging

Record important security and business events.

Examples:
- login
- failed login/security events where available
- permission changes
- file upload
- file deletion
- flight processing
- imagery processing (ARCHITECTURE.md §10a)
- observation accepted, amended or rejected, and by whom (ARCHITECTURE.md §7)
- report generation
- report delivery: sent, and opened where known (ARCHITECTURE.md §23)
- invoice changes
- document access where appropriate
- administrative changes

Audit logs must be protected against unauthorized modification.

Enforcement: audit tables are append-only at the database grant level — the application's database role has `INSERT`/`SELECT` only, no `UPDATE`/`DELETE`, on audit tables, and no API endpoint modifies or deletes audit records (ARCHITECTURE.md §21). Where a GDPR erasure request requires removing personal data from an audit row, the row is anonymized in place rather than deleted (§22).

---

## 15. Logging Rules

Do not log:
- passwords
- authentication tokens
- full payment credentials
- private document contents
- unnecessary personal information

Logs should use IDs rather than sensitive values where possible.

---

## 16. API Security

All production APIs must use HTTPS.

Implement where appropriate:
- authentication
- authorization
- request validation
- rate limiting
- pagination
- maximum request sizes
- safe error messages

Do not return stack traces or internal implementation details to users in production.

---

## 17. Frontend Security

Never place:
- database credentials
- service-role keys
- private API keys

in browser-exposed code.

Treat all client input as untrusted.

Use framework-supported protections against XSS/CSRF where applicable.

Avoid injecting raw HTML unless it is explicitly sanitized and required.

---

## 18. Dependency Security

Use automated dependency scanning.

Keep:
- Python packages
- npm packages
- OS/container dependencies

reasonably current.

Security-critical updates should be evaluated promptly.

The self-hosted imagery-processing engine (ARCHITECTURE.md §10a) is in-scope infrastructure like any other dependency: its container image and the chosen fork (ODM/NodeODM or ODX/NodeODX) are kept reasonably current, and a fork switch follows the ADR requirement in ARCHITECTURE.md §29.

---

## 19. Production Configuration

Production must never run with development debug settings.

Examples of forbidden production configuration:

```text
DEBUG=true
development secret keys
public database
permissive CORS
public private documents
```

CORS must explicitly allow only required origins.

---

## 20. Backups and Recovery

Production data must have automated backups.

Recovery procedures should be documented.

The recovery plan must cover:
- database
- object storage/source files
- configuration/secrets where recoverable
- application deployment

A backup is not considered useful until restoration has been tested.

---

## 21. Legal/Compliance Safety

The application must not make unsupported claims such as:

> "This flight is legal."

Instead:

> "No relevant restriction was identified in the configured sources. Operator verification required."

All legal/compliance information should identify:
- source
- version/date
- jurisdiction
- effective date where available

The same discipline applies to observations (ARCHITECTURE.md §7; PROJECT_SPEC.md §3a): the system may report a measured value or a statistical deviation, but must not independently name a disease, pest or other cause. A causal explanation is a human judgement and requires a recorded signer, not a system-generated claim.

---

## 22. Data Protection and Retention (GDPR)

The platform targets EU-based agricultural drone operators and stores personal data (customer contacts, operator accounts) alongside precise field-location and operational data. GDPR applies regardless of where infrastructure happens to be hosted, so this section is mandatory, not aspirational.

### Legal basis

- Customer and job data: processed under contract performance (delivering the requested drone service) and the operator organization's legitimate interest in its own operational records.
- Marketing/non-essential communication, if ever added, requires separate, explicit consent — it must not piggyback on the contract-performance basis above.

### Data residency

- Production infrastructure (managed PostgreSQL/Supabase project region, object storage region, map tile/data providers) must be EU-hosted by default. Any exception (e.g. a non-EU map/weather provider) must be documented and, where personal or precise location data is involved, backed by a valid transfer mechanism (e.g. SCCs).
- The imagery-processing engine (ARCHITECTURE.md §10a) is self-hosted specifically so that reconnaissance imagery, which can contain identifiable property and operational detail, never leaves EU infrastructure as a side effect of using a third-party processing service. This is a data-residency requirement, not only a cost or dependency choice.

### Data minimization

- Only collect the personal data actually needed to deliver and administer the service (customer contact name/email/phone, operator user accounts). Do not add speculative "might be useful later" personal fields.

### Source-reported pilot identity

A drone source file may report the pilot/operator's name (e.g. the DJI Excel enrichment format's `Pliot Name` column — FLIGHT_DATA_SPEC.md §2a, §7). This is personal data about a natural person, stored on the normalized `Flight.pilot_name` and in its `FlightValueProvenance.source_value`, under the same regime as customer contacts below. It is exposed only through the internal/operator-facing flight API, protected by the same organization/RLS isolation as the rest of the flight; the customer-facing structured export (`GET /flights/{id}/export`) omits it entirely by design, not merely by nulling it. See docs/adr/0002-multi-source-flight-and-xlsx-enrichment.md decision 5.

### Data subject rights

- **Access/export:** the backend must be able to produce a structured export of all personal data held about a given customer contact or user, across customers, jobs, documents and invoices they appear in.
- **Erasure:** on a valid erasure request, personal identifiers are removed or anonymized in records that are not subject to a longer legal retention requirement (below). Where a record must be retained (e.g. an invoice under tax law, or an audit log entry per §14), the personal identifier is anonymized/pseudonymized in place rather than the record being deleted — the record's non-personal business content (amounts, dates, job reference) is preserved. A `Flight.pilot_name` erasure request follows the same in-place-anonymization pattern (set to `NULL`, plus anonymizing the corresponding `FlightValueProvenance.source_value`) rather than deleting the Flight row, since the row's operational content (coverage, route, timing) has independent retention value.
- **Rectification:** customers/users must be able to have inaccurate personal data corrected through normal record editing; no special mechanism beyond standard update authorization is required.

### Retention periods (defaults — confirm against the operator's actual jurisdiction before production launch)

- **Financial records** (invoices, quotes accepted into a job): retained a minimum of 7 years, per typical NL/EU tax record-keeping requirements. Not eligible for early erasure of financial content; personal identifiers within them may still be anonymized on request where the identifier itself is not required by tax law.
- **Operational records** (flights, reports, source files, maps, processed imagery layers, observations): retained for the life of the organization's account by default, since operators may need historical records for their own customers/compliance. Deletable on an organization's explicit request, subject to the financial-record floor above where invoices reference the same job.
- **Audit logs**: retained for a minimum of 1 year for security/incident-investigation purposes; personal identifiers within them follow the erasure rule above rather than deletion (§14).
- Retention periods are configuration, not hard-coded constants, so they can be adjusted per legal advice without a code change.

### Sub-processors

- Any third party that processes personal data on the platform's behalf (Supabase, object storage provider, map/tile provider, error-tracking/observability vendor) requires a Data Processing Agreement (DPA) before production use. Maintain a list of active sub-processors. The self-hosted imagery-processing engine (ARCHITECTURE.md §10a) is infrastructure the organization itself runs, not a sub-processor, precisely because it is self-hosted; if a managed/hosted alternative is ever used instead, it must be added to this list and assessed under this section like any other sub-processor.

### Portability beyond GDPR export

The data-subject export described above is scoped to *personal* data about one identifiable individual. It is not the same thing as, and does not substitute for, full-dossier portability: an organization's ability to export its complete dossier — raw source files, derived imagery layers, observations, reports, quotes, invoices, audit history — in open formats, at any time, without assistance. That broader commercial and regulatory commitment is defined in PROJECT_SPEC.md §22, driven by the Data Act (Regulation (EU) 2023/2854) rather than GDPR, and applies regardless of whether the exported data is personal.

### Breach notification

- A personal-data breach follows the incident-response procedure (§24) and, where required by GDPR Art. 33/34, includes assessment of the 72-hour supervisory-authority notification requirement. This must be a documented, rehearsed procedure before production launch, not improvised during an actual incident.

---

## 23. AI Safety Rules

AI coding agents must not:
- disable security controls to make tests pass
- remove authorization
- expose private storage
- add secrets
- bypass migrations
- silently change permission logic
- generate legal rules from general model knowledge
- fabricate missing drone data
- let a system-generated observation reach a customer-facing surface without a recorded human acceptance (§21; ARCHITECTURE.md §2.8, §7)
- switch or introduce an imagery-processing engine fork without an ADR (§18; ARCHITECTURE.md §29)

Any security-sensitive architectural change requires explicit review.

---

## 24. Incident Response

The application should eventually support:
- error monitoring
- security event monitoring
- credential rotation
- account/session revocation
- backup restoration

A documented incident-response procedure should exist before production launch.

---

## 25. Security Definition of Done

A feature is not production-ready if it:
- exposes cross-tenant data
- bypasses authorization
- stores secrets insecurely
- accepts unsafe uploads
- leaks sensitive information in logs
- disables required security checks
- cannot be migrated safely
- cannot fulfill a data-subject export or erasure request (§22)