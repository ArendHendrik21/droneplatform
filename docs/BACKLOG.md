# Backlog

Tracked items deliberately not implemented yet, and why. Not a sprint board -
a durable record so a deferred decision doesn't get silently forgotten or
re-litigated from scratch (ARCHITECTURE.md §29 rule 15: "explain
architectural deviations before implementing them").

## Job completion workflow

`JobStatus.COMPLETED` exists in the schema but has no reachable transition
(`backend/app/jobs/models.py`, `backend/app/api/v1/jobs.py`). This is
deliberate, not an oversight: PROJECT_SPEC.md §18 says completion should
reflect real operational/reporting/compliance state ("missing flight data,
incomplete report, missing documents, unresolved compliance checks, missing
invoice"), not a bare status toggle - and every one of those checks depends
on a domain (Compliance, Reports, Documents, Invoices) that does not exist
yet. Making COMPLETED reachable before those domains exist would mean either
a meaningless toggle or invented completion criteria not grounded in any
real check.

**Trigger to revisit:** once at least one of Reports/Documents/
Compliance/Invoices exists, design the completion checklist against real
checks, not before.

## Existing technical backlog

1. **Real-browser visual verification of MapLibre rendering** - the
   automated Chrome tab used for this project's browser verification cannot
   render WebGL content (`document.visibilityState` stays `"hidden"`,
   suspending `requestAnimationFrame` - proven with a controlled test,
   commit `a3e1c0a`). The underlying map code is verified correct by other
   means (unit tests, console/network inspection); a real foregrounded
   browser session would still be worth doing once available.
2. ~~**`alembic heads` / `sys.path` issue**~~ - resolved: `alembic.ini` now
   puts both the backend root and the `alembic/` directory on `sys.path`
   for every command (`prepend_sys_path`, newline-separated so paths with
   spaces are safe), so static commands import `rls_helpers` too.
3. **Playwright/E2E implementation** - named in ARCHITECTURE.md §4 and
   required by TESTING.md §14/§17's CI pipeline; never added. (The frontend
   Vitest suite now runs in CI, after a `next typegen` step that the
   typecheck needed on a clean checkout.)
4. **Time zone of the DJI file-name timestamp** - the naming convention is
   now established from real exports (`<name>_<YYYYMMDDhhmmss>_R<record>.kml`,
   docs/research/dji-agras-bronformaten.md §5a) and parser v2 stores the
   timestamp in `task_metadata`, but its time zone is not: the demo set fits
   UTC+8 better than local time. Until one flight is checked against the
   AGMS web interface, it is not used as `started_at`.
5. **XAG local start time** - parser v2 reads `work duration` (s) and keeps
   `work time` as a local wall-clock start in `task_metadata`, since the file
   gives no time zone. Turning it into `started_at` needs the zone of the
   field (e.g. from the route's location) - deferred.
6. **DJI/XAG cloud/platform API integration** - intentionally future
   (FLIGHT_DATA_SPEC.md §21); no legal/API access established.
7. **Dedicated enrichment-file reprocessing UX/API** - if later required;
   today reprocessing targets a Flight's primary source only.
8. ~~**Property boundary capture**~~ - resolved by this milestone
   (docs/adr/0004-property-boundary.md): drawn, GeoJSON import, and
   derive-from-flight are all implemented, with versioning.
9. **Job completion workflow** - see above; kept here as the backlog pointer.
10. **Full role-based authorization** - Customers, Properties, Jobs,
    Flights and Application records are all gated behind
    `require_staff_role` (every role except `read_only_customer`, which has
    no defined product surface yet - `backend/app/auth/dependencies.py`).
    Still open: a more granular matrix (e.g. restricting delete/
    administrative actions to owner/administrator specifically) - today
    every staff role has identical permissions on every gated endpoint.

## Property/Customer-adjacent items deferred out of this milestone

- **Job-assigned operator** (`assigned_operator_user_id`) - PROJECT_SPEC.md
  §5 lists "operator" among Job-creation fields, but wiring it up needs an
  "list organization members" capability that doesn't exist yet and is
  tangential to the Customer/Property focus of this milestone. Cheap to add
  later (one nullable FK column) - not a structural risk to defer.
- **KML import for Property boundaries** - only GeoJSON import is
  implemented (docs/adr/0004-property-boundary.md §4): KML has no
  established "which element is the boundary" convention for a general
  document the way FLIGHT_DATA_SPEC.md defines for DJI/XAG flight sources.
- ~~**Reconciling a Flight's reported boundary against its Property's
  boundary**~~ - resolved for coverage by docs/adr/0006-parcel-coverage.md
  (`GET /jobs/{id}/parcel-coverage`: covered, not covered, sprayed outside,
  sprayed twice). Still open: spraying beyond an XAG file's own boundary is
  invisible, because flight coverage is stored clipped to it (ADR 0006 §5),
  and turns/transits count as sprayed (no pump on/off in the KML).

## Application record items deferred out of this milestone

See docs/adr/0005-application-record.md for the decisions these follow from.

- **Annex parts B and C** (closed spaces, seed treatment) - `type_of_use`
  already has the values, the API rejects them with a 422. Each part has its
  own field list in the Annex of Regulation (EU) 2023/564; model them when an
  operator actually needs them, not before.
- ~~**Per-organization time zone**~~ - resolved (alembic 0011): each
  organization has an IANA `time_zone` (default Europe/Amsterdam, set by an
  owner/administrator under Settings), and each Application record stores
  the zone it was made in, so changing the setting never reinterprets an
  existing record. Still fixed: the DJI file-name timestamp (item 4) and the
  XAG local start (item 5) are not yet turned into `started_at` with it.
- ~~**Parcel reference from the property**~~ - resolved (alembic 0012):
  `Property.parcel_reference` is entered once and new Application records
  inherit it (provenance: user_entered, source "property") unless the
  operator types another. Still open: importing it from a parcel registry -
  BRP Gewaspercelen carries no parcel identifier, so that needs another
  source per Member State.
- **Crop and product master data** - crop name, EPPO code and authorisation
  number are free input with format checks only. A lookup against the Ctgb
  product register and the EPPO database would prevent typos, but adds an
  external dependency that must be versioned (ARCHITECTURE.md §22).
- ~~**Report**~~ - done: versioned, frozen customer report with PDF
  (docs/adr/0007-customer-report.md).
- ~~**ReportDelivery**~~ - done: recorded deliveries and expiring,
  revocable share links (docs/adr/0008-report-delivery.md).
- **E-mail sending by the platform** - a report delivery channel that needs
  a mail provider, sender domain setup (SPF/DKIM) and bounce handling.
- **Quantity applied: liquid or product?** - prefill puts the spray liquid
  the drones measured (product plus water) in `quantity_applied_value`, with
  a note. PROJECT_SPEC.md §13a says "quantity actually applied" without
  saying of what. If it should be the product quantity, it is dose × area
  (or tank-mix share × liquid), entered or calculated - not measured. Ask
  operators which one they and their customers mean (ADR 0005, correction).
- ~~**Job completion**~~ - an Application record with `missing_fields` is an
  open completion point naming the fields (docs/adr/0015-attention.md).
- ~~**Observation photos**~~ - done (docs/adr/0016-observation-photos.md).
  Still open: photos in the customer report, thumbnails.
- **Members directory** - show who signed an observation or report by name;
  users RLS is self-only today, so the UI shows "Signed" without a name.
- **DJI Agras data access** - DJI's Mobile SDK v5 lists enterprise and
  consumer aircraft but no Agras models, so reading flights directly from an
  Agras controller is not an option today; the routes are file export (as
  now) or DJI SmartFarm. Recheck when DJI publishes Agras support.
- ~~**Credit invoices**~~ - done (docs/adr/0010-quotes-invoices.md, addendum).
- ~~**Job completion** (PROJECT_SPEC.md §18)~~ - done (docs/adr/0011-job-completion.md).
  Documents (ADR 0012) and the compliance checklist (ADR 0013) are part of
  the completion list.
- **Documents** (PROJECT_SPEC.md §16) - uploaded documents done
  (docs/adr/0012-documents.md). One list of all files per job and the job
  dossier as ZIP done (docs/adr/0018-job-dossier.md). Still open: virus
  scanning of uploads.
- ~~**Export van de hele organisatie**~~ - done (docs/adr/0019-organization-export.md).
  Nog open: oude exportarchieven opruimen, streamend downloaden van grote
  archieven, importeren in een nieuwe organisatie.
  Reminders before expiry: calendar subscription link, one-off download and
  planned-date check done (docs/adr/0017-expiry-calendar.md); reminders sent
  by the platform itself wait for e-mail sending.
- **Directe agendakoppeling (Google/Microsoft, OAuth)** - kerstvakantie.
  Afspraken direct in de agenda schrijven in plaats van een abonnementslink.
  Nodig: Google Cloud-project met verificatie voor agendatoegang,
  Microsoft-app-registratie, platform online met eigen domein, versleutelde
  opslag van tokens per gebruiker. Zie docs/adr/0017-expiry-calendar.md.
- ~~**Eerste upload als eerste minuut**~~ - done (docs/adr/0014-intake-summary.md).
- **Compliance-laag** (PROJECT_SPEC.md §6, §7) - checklist per opdracht gebouwd
  (docs/adr/0013-compliance-checklist.md), register in
  backend/app/compliance/rules.py met EU, Italië, Toscane en Zuid-Tirol.
  Nog open: andere landen, locatie afleiden uit de perceelgeometrie,
  meldingen bij gewijzigde regels. Onderzoek en open vragen voor de eerste
  operator (bijlage A): docs/research/compliance-italie-toscane-eu.md.
- **Rapport in de taal van de teler** - done voor NL/EN/IT/DE
  (docs/adr/0020-report-languages.md). Nog open: Italiaanse en Duitse
  teksten laten nakijken door iemand uit het vak; offertes en facturen in
  andere talen; Italiaanse e-facturatie (SDI/FatturaPA) eerst uitzoeken.
