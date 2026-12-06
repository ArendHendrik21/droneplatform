# 0018: Jobs flown with several aircraft

## Context

Operators fly several drones on one parcel: one pilot per drone, or one
pilot flying several from a single controller. DJI's Agras controllers have
a Multi-Aircraft Control mode (three to five aircraft per controller,
depending on the model). Each drone exports its own flight logs, so a job
ends up with KML files from several aircraft.

The platform already accepts several flights per job, sums them on the job
page, takes the union for parcel coverage (ADR 0006) and lists the distinct
aircraft in the application record's equipment field. What was missing:
which drone did what, and whether flights of different drones were flown at
the same time. That matters to the operator (which drone sprayed how much),
to the dossier (the record names the equipment and the person applying)
and to the aviation side (EASA expects a designated remote pilot per
operation; one pilot flying several aircraft has to fit the operator's
authorisation).

Controlling the drones from the platform was considered and is out of
scope: it would be flight-control software (safety-critical, part of the
operational authorisation), DJI already offers it in the controller, and
DJI's Mobile SDK has no Agras support (docs/BACKLOG.md). The platform
documents the work; it does not fly it.

## Decision

- `app/jobs/aircraft.py`, pure functions, and `GET /jobs/{id}/aircraft`
  (staff only, recomputed on every request like parcel coverage).
- **An aircraft is manufacturer + hardware identifier.** For DJI KML that
  is `Flight Controller ID`, stable per aircraft (not the per-session
  `serial_number` of the DJI cloud API, research doc §4.2); for XAG,
  `serial number`. A flight without an identifier belongs to no aircraft
  and is listed as unidentified. Flights are never grouped on the nickname
  ("Aircraft Name"): two drones can share one, and ADR 0002 already
  rejected the nickname as an identity. The nickname is the display label.
- **Figures per aircraft**: flights, application/reconnaissance count,
  flight time, litres, and the sum of per-flight calculated areas. A sum
  covers only flights carrying the value; the number without it is
  returned next to it, and no value at all stays `null` (ARCHITECTURE
  §2.3). The area sum counts an aircraft's own overlap twice and says so;
  the job's area on the parcel stays the coverage figure.
- **Overlapping flights**: for each pair of flights of different aircraft,
  the time windows are compared when both rest on the same basis:
  `recorded` (started_at plus ended_at or duration), `file_name` (DJI AGMS
  file name timestamp plus duration) or `local_clock` (XAG local start plus
  duration). Different bases are not compared - a UTC time and a clock time
  without a zone are not on one axis - and are counted as incomparable.
  For `file_name` and `local_clock` the zone is unknown and assumed equal
  for both files; the page says so. Whether the file name stamp marks the
  start or end of a flight does not change the overlap as long as both
  files use the same convention.
- **Signals, never verdicts** (SECURITY §21, PROJECT_SPEC §7):
  `same_pilot_concurrent_aircraft` when overlapping flights of different
  aircraft name the same pilot ("check that your operational authorisation
  covers one remote pilot flying several aircraft at once"),
  `unidentified_aircraft`, and `concurrency_partly_unknown`. An unknown
  pilot is never treated as the same pilot. Absence of a signal is not
  permission.
- The job page shows an Aircraft section when there is more than one
  aircraft (or flights that could not be assigned), and the flight list
  names the drone per flight (`aircraft_identifier`, `aircraft_nickname` on
  `GET /jobs/{id}/flights`).
- Pilot names are source-reported personal data (FLIGHT_DATA_SPEC §7) and
  appear only in this internal view, not in the customer report.
- The synthetic Dutch demo job is now flown by two drones with one pilot,
  so the demo shows the section.

- **Customer report** (snapshot schema 4): the flights section carries the
  same per-aircraft grouping, built through the same `flight_input` +
  `summarize_job_aircraft` as the job page, so the report cannot group or
  sum differently. Per aircraft: the operator's name for it, make and
  model, serial, flights, flight time and volume, each partial sum with
  "x van y". Each flight's aircraft cell names the drone ("T50-01 (DJI
  Agras T50)"), as the internal flight list does. Shown in the PDF and the
  web preview when more than one aircraft flew the job, or when flights
  could not be assigned. Left out on purpose: pilot names (internal,
  FLIGHT_DATA_SPEC §7), the summed area per aircraft (counts overlap twice;
  the coverage section has the job's area) and the overlap signal (it is
  for the operator to act on). Older snapshots have no aircraft list and
  render as before.

- **Applicator with several pilots**: one record per job, as before. When
  every application flight names a pilot and they differ, prefill fills
  `applicator_name` with all of them ("J. de Vries; M. Rossi", flight
  order) as a calculated value with its method, instead of leaving it
  empty (prefill version 2). A flight without a pilot leaves the field to
  the operator: a list with a gap would read as complete. Splitting the
  record per pilot was rejected - it would divide area, dose and start
  time, the Regulation (EU) 2023/564 fields, between drones that worked
  the same parcel. `applicator_name` is an extra field, not one the
  regulation lists, and stays out of the customer copy.

## Not done here

- A pilot per aircraft in the customer report.
- Colouring coverage per aircraft on the map.
- A fleet register (aircraft as their own records with registration,
  insurance and maintenance documents across jobs).
