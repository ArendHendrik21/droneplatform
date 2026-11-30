# 0012: Documents

## Context

PROJECT_SPEC.md §16: documents can be uploaded, attached to a job or a
customer, and versioned. SECURITY.md §13: originals are kept with checksum,
upload time, uploader and source. The compliance layer (§6, §7;
docs/research/compliance-italie-toscane-eu.md) needs evidence, and evidence
is a document: an operational authorisation, an operator registration, a
pilot or pesticide-user certificate, insurance, a SCIA, a product label, a
subsidy decision.

## Decision

### 1. One row per version

`documents` (alembic 0020). A row holds the descriptive fields (kind, title,
reference, issuer, valid from/until, notes) and one file: original name,
sniffed type, size, SHA-256, storage key, uploader. The file columns never
change (column grants and a trigger). A new version is a new row with
`supersedes_id`; the old row gets `superseded_by_id` and stays. There is no
DELETE: a document is withdrawn with a reason, also once.

### 2. Three scopes

No customer and no job: an organization document (permits, registration,
certificates, insurance, subsidy). `customer_id`: a customer document.
`job_id`: a job document, which also carries the job's customer, so a
customer's documents include those on its jobs. Scope and file are fixed
at upload.

### 3. Upload rules

PDF, PNG, JPG, DOCX, XLSX, up to 25 MB. The type is decided by the content
(magic bytes), not by the name or the browser's claim. The file name is
reduced to its last part with unsafe characters replaced. The storage key
has a random part (SECURITY.md §8).

### 4. Download

`GET /documents/{id}/file` recomputes the SHA-256 before serving and refuses
a file that no longer matches. The response carries the checksum. The
frontend proxies the download server-side, like the report and invoice PDFs.

### 5. Validity at completion

Authorizations, operator registrations, certificates and insurance of the
organization are checked against the job's flight days (from flight data,
or from DJI file names, marked as not verified). One that was not valid on
every flight day is an open point at completion (ADR 0011). The platform
does not decide which documents are required: with none recorded the check
is "not applicable", never "done".

### 6. Changes are audit events

Upload, new version, change of descriptive fields (with old and new values)
and withdrawal.

## Not done here

- Generated documents (quote, invoice and report PDFs) stay in their own
  tables; a single list of all documents of a job is a later view.
- Compliance checks that point to a document as evidence (next step).
- Reminders before a permit or insurance expires; the list shows it.
- Virus scanning of uploads.

## Consequences

- Permits and certificates live in one place and their validity is visible
  where the work is completed.
- A renewed permit is a new version; what was valid when is kept.
