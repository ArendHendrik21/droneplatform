# 0003: Local Supabase Auth for browser-level testing

## Context

Every prior milestone's browser verification stopped at the login page: the
frontend's Supabase client (`@supabase/ssr`) had no real Supabase project to
authenticate against locally (`.env.example` ships a placeholder
`https://your-project.supabase.co`), so the authenticated flow (Job → upload
→ processing → Flight → map → reprocess) could only be verified through
backend integration tests and frontend component tests with mocked auth, not
a real browser session. This ADR covers how local Supabase Auth was added to
close that gap.

## Decision

Run Supabase's official local development stack (`supabase start`, via the
`supabase` CLI pinned as a root-level devDependency, `supabase/config.toml`
committed) **for Auth only**, entirely decoupled from this platform's own
database:

- `supabase/config.toml` disables every local Supabase service this platform
  doesn't use: `storage` (we use our own `StorageService`/MinIO,
  ARCHITECTURE.md §11), `realtime` (§32, no event bus), `edge_runtime` (§2.2,
  business logic lives in FastAPI only), `analytics`. `api`, `db`, `auth`,
  and `studio` stay enabled - the minimum needed to serve a working Auth API
  locally, plus a UI to inspect local test users.
- `auth.signing_keys_path` is enabled, so local Supabase issues ES256
  (asymmetric) JWTs and serves them at
  `http://127.0.0.1:54321/auth/v1/.well-known/jwks.json` - the same shape a
  real Supabase project's JWKS endpoint has. This means **zero backend code
  changes were needed**: `app/auth/jwt.py`'s existing `PyJWKClient`-based
  verification (ES256/RS256 only, ARCHITECTURE.md §19) works against local
  Supabase exactly as it does against a real project. The signing key itself
  (`supabase/signing_keys.json`) is generated once per developer via
  `supabase gen signing-key ES256` and gitignored, never committed
  (SECURITY.md §7) - Supabase's own tooling warns against committing it, and
  nothing about it needs to be shared across developers' machines.
- Local Supabase's own bundled Postgres (port 54322) is **never touched** by
  this platform - no Alembic migration targets it, no application code
  queries it, and no business schema is ever created there. It exists solely
  as GoTrue's private internal user/session store, exactly as opaque to this
  application as a real hosted Supabase project's database already is today
  (`app/auth/dependencies.py` only ever reads a JWT's `sub`/`email` claims,
  never queries Supabase's database directly). This platform's system of
  record remains, unchanged, `docker-compose.yml`'s own `postgres` service
  (PostgreSQL 18 + PostGIS, ARCHITECTURE.md §4).

## Alternatives considered

**Point this platform's own Alembic migrations at Supabase CLI's bundled
Postgres**, mirroring production's real topology (a single Supabase-managed
Postgres cluster holding both Supabase's own schemas and this platform's
`public` schema). Rejected for local dev specifically: `supabase start`
currently provisions PostgreSQL 17, not 18 (ARCHITECTURE.md §4's pinned
target and what `docker-compose.yml`'s `postgis/postgis:18-3.6` already
runs) - adopting it as the local dev database of record would mean
developing against a different major version than production without an
explicit version-policy change, which ARCHITECTURE.md §4's versioning policy
requires going through an ADR for, not adopting silently as a side effect of
an Auth-focused change. It would also retire the existing `docker-compose.yml`
Postgres service for anyone using local Supabase, which is a bigger,
riskier change than "add local Auth" - and is exactly the kind of
replace-the-existing-architecture move this task was explicitly told not to
make.

**Hand-roll a minimal GoTrue-only container pointed at our own
`docker-compose` Postgres**, connecting the two more tightly (Auth's schema
alongside our own in one instance, no second Postgres container at all).
Rejected: this requires manually replicating what `supabase start` already
does correctly and keeps maintained (GoTrue's own role/schema/extension
provisioning, and a Kong (or equivalent) gateway in front of it so
`@supabase/supabase-js` finds `/auth/v1/*` routes where it expects them) -
meaning hand-building and maintaining a second, unofficial "mini Supabase"
integration ourselves. That is a materially larger, more fragile, less
"official/current" surface than running the tool Supabase ships and tests
for exactly this purpose, for a real security-relevant integration (JWT
issuance/verification) where subtle mistakes are costly. The decoupled
approach above gets the same practical outcome (one application database,
zero schema overlap) without reimplementing Supabase's own internals.

## Consequences

- `npx supabase start` (from the repo root) is a new, optional step in local
  dev - required only for exercising real authenticated browser flows, not
  for backend/frontend test suites (which already mock auth independently -
  `backend/tests/api/conftest.py`'s local JWKS server, and this milestone's
  Vitest component tests).
- Two local Postgres instances now exist on a developer's machine when both
  are running (`docker-compose`'s on 5432, Supabase CLI's on 54322) - by
  design, per the "Decision" section above; they are never connected, never
  share credentials, and a developer never runs this platform's own
  migrations against the Supabase one.
- `supabase/config.toml` and this ADR are the durable record of *why* only
  `api`/`db`/`auth`/`studio` are enabled - if a future feature genuinely
  needs Supabase Storage/Realtime locally, that's a new decision to make
  explicitly, not something to silently re-enable.
