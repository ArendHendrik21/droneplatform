# 0019: Export of the whole organization

## Context

PROJECT_SPEC.md §22: an organization must be able to export its complete
dossier in open formats, at any time, without assistance. The Data Act
(Regulation (EU) 2023/2854) requires this in substance, with switching
charges gone by 12 January 2027. ADR 0018 made the dossier of one job; an
organization with many jobs should not have to download them one by one,
and some data (customers, properties, documents and observations not on a
job, the audit log as a whole) belongs to no single job.

## Decision

- `organization_exports` (alembic 0024): one row per requested export,
  status pending → ready or failed. The application role may update only
  the columns the task fills in; no DELETE, so every export stays on
  record.
- `POST /organization/exports` starts a background task (Celery,
  `dossier.organization_export`); one at a time per organization (409 while
  one is pending). `GET /organization/exports` lists the last ten;
  `GET /organization/exports/{id}/file` serves the archive after checking
  it against its SHA-256. Requesting, finishing and downloading are audit
  events.
- Owners and administrators only: the archive holds everything, members and
  the full audit log included — the same roles that manage settings.
- The archive:
  - `jobs/<reference>-<id>/`: each job's dossier, laid out exactly as the
    job export (ADR 0018), built by the same code.
  - `data/`: the organization, members (user id and role), customers,
    properties with every boundary version, documents and observations not
    on a job, calendar links (without tokens) and the complete audit log.
  - `files/`: the files of documents and photos not on a job, each checked
    against its checksum; a file missing or not matching is named in the
    manifest with the reason, never silently dropped.
  - `manifest.json`, `README.txt`.
- The task writes the archive to a temporary file (ZIP64), stores it like
  any other file and records its checksum, size and a summary (jobs, files,
  files left out). Settings shows the exports, refreshes while one is being
  prepared, and groups files left out by reason.
- Member e-mail addresses are not in the archive: the database lets each
  user read only their own user row (alembic 0002), and the export does not
  get around that.

## Not done here

- Expiry or removal of old export archives from storage.
- Streaming very large archives straight from storage to the browser; the
  download is read into memory per request now.
- Importing an export into a new organization.
