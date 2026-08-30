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
2. **`alembic heads` / `sys.path` issue** - static Alembic commands
   (`heads`, `history`, `show`) don't execute `env.py`, so
   `alembic/versions/*.py` files that `from rls_helpers import ...` (relying
   on `env.py`'s `sys.path.insert`) fail under those commands specifically.
   `alembic current`/`upgrade`/`downgrade` are unaffected (verified). Not
   blocking; predates this milestone.
3. **Playwright/E2E implementation** - named in ARCHITECTURE.md §4 and
   required by TESTING.md §14/§17's CI pipeline; never added. The frontend's
   own Vitest suite also isn't wired into CI yet (`.github/workflows/ci.yml`
   frontend job has no test step).
4. **Reliable filename-derived DJI flight date rule** - deferred until a
   real fixture establishes the actual naming convention (no invented rule).
5. **XAG work-time/duration parsing** - deferred until a reliable source
   establishes the field mapping.
6. **DJI/XAG cloud/platform API integration** - intentionally future
   (FLIGHT_DATA_SPEC.md §21); no legal/API access established.
7. **Dedicated enrichment-file reprocessing UX/API** - if later required;
   today reprocessing targets a Flight's primary source only.
8. ~~**Property boundary capture**~~ - resolved by this milestone
   (docs/adr/0004-property-boundary.md): drawn, GeoJSON import, and
   derive-from-flight are all implemented, with versioning.
9. **Job completion workflow** - see above; kept here as the backlog pointer.
10. **Full role-based authorization** - this milestone gates Customers,
    Properties, and Jobs behind `require_staff_role` (every role except
    `read_only_customer`, which has no defined product surface yet -
    `backend/app/auth/dependencies.py`). **Flights endpoints
    (`backend/app/api/v1/flights.py`) remain ungated by role** - out of
    scope for this milestone, tracked here as the remaining gap. A more
    granular matrix (e.g. restricting delete/administrative actions to
    owner/administrator specifically) is also not yet defined - today every
    staff role has identical permissions on every gated endpoint.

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
- **Reconciling a Flight's reported boundary against its Property's
  boundary** ("does this flight match the registered parcel?") - squarely a
  future coverage/compliance question; both boundaries already exist
  independently and are queryable, so this is additive whenever it's built.
