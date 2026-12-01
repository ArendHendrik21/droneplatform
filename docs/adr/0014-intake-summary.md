# 0014: Intake summary after an upload

## Context

docs/BACKLOG.md ("Eerste upload als eerste minuut"): after uploading flight
logs, the operator should see in one place what was read, with real numbers,
what is missing, and what to do next. Until now an upload returned to the
job page, where processing status, flights, coverage and open points are
spread over many sections. Operators export flight logs per flight, so an
upload is usually several files.

## Decision

- The upload form takes several files at once. Each is uploaded on its own
  (the backend contract is one file per request); refused files are named.
  When at least one file is accepted, the operator goes to
  `/jobs/{id}/intake?since=<moment before the first upload>`.
- `GET /jobs/{id}/intake?since=` summarises the source files uploaded since
  that moment: their processing state (with the error of a failed file), the
  flights they produced (count by type, days, aircraft, products, applied
  volume), the parcel coverage of the job, and the job's open completion
  points (ADR 0011). The page refreshes every two seconds until no file is
  pending or running.
- Values not in the files stay absent: no volume is "no volume line", not
  0 l; dates taken from DJI file names are marked as such (ARCHITECTURE.md
  §2.3, §2.4).
- Each open point links to the section of the job page where it is dealt
  with.
- On a job without flights, the upload form is open by default.

## Not done here

- Uploading many files in one request, or a background batch.
- Creating the property from the flights' field boundaries in this step.

## Consequences

- The first minute after an upload shows the value of the dossier: what the
  files say and what is still missing, in one screen.
