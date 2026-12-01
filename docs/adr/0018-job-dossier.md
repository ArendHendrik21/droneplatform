# 0018: All files of a job, and the job dossier as one download

## Context

PROJECT_SPEC.md §16 lists generated documents (quotes, invoices, reports)
next to uploaded ones, and BACKLOG asked for one list. §22 makes portability
a product promise: an organization must be able to export its complete
dossier — raw source files, observations, reports, quotes, invoices, audit
history — in open formats, at any time, without assistance (Data Act,
Regulation (EU) 2023/2854). Until now the files of a job sat in five
sections of the job page, and the original flight source files could not be
downloaded at all.

## Decision

- `GET /jobs/{id}/files`: one list of every stored file of the job: flight
  source files, documents, observation photos, and the report, quote and
  invoice PDFs. Each entry has its checksum, size where recorded, state
  (current, superseded, withdrawn) and a download link. Documents are the
  job's own, the customer's, and the organization's permits, registrations,
  certificates and insurance whose validity overlaps the job's flight days
  (all versions, so it shows which one applied); without flight days the
  planned date counts, and without either only the current ones.
- `GET /flight-source-files/{id}/file`: the original upload, after checking
  it against the checksum recorded at upload.
- `GET /jobs/{id}/dossier.zip`: the job dossier.
  - `files/`: every file in the list, byte for byte, each checked against
    its recorded SHA-256 first. A file that is missing from storage or does
    not match is not put in; `manifest.json` lists it with
    `"included": false` and the reason. Nothing is silently dropped.
  - `data/*.json`: every database row of the job, table by table, as stored
    (geometry as GeoJSON, missing values null). Only internal storage keys
    are left out. Includes `audit_log.json` with the entries about the job
    and everything in it.
  - `application-records/`: the 2023/564 records in the JSON and CSV of the
    customer export.
  - `manifest.json` and `README.txt`: what is in the archive and how to
    verify a file.
  - The export is an audit event with the archive's SHA-256 and the ids of
    files left out.
- Job page: "All files" section with the list grouped by kind and the
  dossier download.

## Not done here

- An export of the whole organization (all jobs, customers, properties) in
  one go. The job dossier is the building block; a full export needs a
  background task and a download that outlives the request.
- Building the ZIP in the background for very large jobs; it is built in
  memory per request now.
