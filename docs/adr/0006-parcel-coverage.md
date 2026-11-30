# 0006: Parcel coverage - comparing a job's flights with its parcel

## Context

Each Flight already carries a calculated coverage geometry: its route
buffered by the source-reported swath width (FLIGHT_DATA_SPEC.md §12,
`app/geospatial/coverage.py`), clipped to the flight's own field boundary
when the source file has one (XAG files do, DJI AGMS files do not). Each
Property has a versioned boundary (docs/adr/0004-property-boundary.md).

What was missing is the comparison between the two, which is the question
a grower, an inspector or an insurer asks of a spraying job, and which
docs/BACKLOG.md listed as "reconciling a Flight's reported boundary against
its Property's boundary":

- how much of the parcel was covered, and where was it missed;
- how much was sprayed outside the parcel;
- how much of the parcel was sprayed more than once.

Open questions:

1. Per flight or per job?
2. Stored or calculated on request?
3. Which boundary version?
4. Which flights count?
5. What if a flight's coverage was clipped to its source boundary?

## Decision

### 1. Per job, with per-flight contributions

The parcel is a property of the job (`Job.property_id`), and a parcel is
covered by all of a job's flights together, so the result is per job:
`GET /jobs/{job_id}/parcel-coverage`. It also lists each flight's area
inside and outside the parcel, so the job page can point at the flight that
strayed.

### 2. Calculated on request, not stored

The result is fully determined by stored data (each flight's coverage
geometry and one boundary version), and recomputing it for a job with a few
dozen flights takes well under a second. Storing it would add a cache that
must be invalidated on every reprocess, enrichment, boundary edit and flight
type change. The response carries `algorithm_version` and
`calculation_crs` (ARCHITECTURE.md §14) so that a future report that does
pin these figures can store them together with what they were based on.

### 3. The property's current boundary, pinned in the response

The response names `boundary_id` and `boundary_version`. A report that
freezes the figures stores those ids too; the boundary history
(ADR 0004 §3) keeps the version reproducible after the operator redraws.

### 4. Application flights only

Reconnaissance flights (PROJECT_SPEC.md §9) do not spray, so they do not
cover anything. They are counted (`other_flight_count`) but not used.
Application flights without a coverage geometry (no route, or no swath width
in the file) are listed in `flights_without_coverage` with a warning, never
estimated (FLIGHT_DATA_SPEC.md §12: calculated, never invented).

### 5. Clipped coverage is flagged, not reconstructed

A flight whose stored coverage was clipped to its own source boundary
cannot show spraying beyond that boundary. Rather than recomputing the
unclipped buffer here (a second coverage algorithm next to
`app/geospatial/coverage.py`), the response carries the warning
`outside_spraying_partly_invisible`. If outside-spraying for XAG jobs turns
out to matter, the fix belongs in the flight coverage step (store the
unclipped buffer too), not here.

### Calculation

In the UTM zone of the parcel (app.geospatial.crs):

- covered = union of all flights' coverage ∩ parcel;
- not covered = parcel − covered;
- sprayed outside = union of all flights' coverage − parcel;
- covered more than once = Σ per-flight inside area − covered (an upper
  bound: transits to and from the take-off point count, see Consequences).

Map geometries drop parts under 1 m² (GPS jitter and buffer seams); every
area figure is computed before that filter.

### Missing pieces are a status

No property, no boundary and no application flights each return HTTP 200
with a `status` (`no_property`, `no_boundary`, `no_application_flights`), so
the job page can say what to do next instead of showing an empty number.

## Consequences

- The job page shows parcel coverage with a map (covered, not covered,
  outside, boundary), labelled as calculated.
- Coverage is only as good as the route and swath width in the file. Turns
  and transits are flown with the pump off, but the route buffer counts them
  as covered; this overstates coverage near headlands and is why the
  figures are called calculated, not measured.
- Application record prefill uses the covered area within the parcel as
  the treated area (Annex A item 5) when the job has a boundary and every
  application flight has coverage: it does not count overlap twice nor
  spraying beyond the parcel, unlike the sum of per-flight areas it
  replaces. Provenance: CALCULATED, source `parcel_coverage`, the boundary
  id and version, CRS and algorithm version. Without a boundary the old
  per-flight sum (flagged as possibly double-counting) remains.
- Not yet done: freezing the figures in a customer report (needs the
  Reports domain, docs/BACKLOG.md).
