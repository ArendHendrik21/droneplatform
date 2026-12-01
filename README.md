# Drone Operations Platform

Production-grade modular monolith for agricultural drone operators. See `ARCHITECTURE.md`, `PROJECT_SPEC.md`,
`FLIGHT_DATA_SPEC.md`, `SECURITY.md` and `TESTING.md` for the full specification - these are the source of
truth for every decision below.

## Repository layout

```text
repo/
├── backend/    # FastAPI application + Celery workers (same codebase, separate processes)
├── frontend/   # Next.js application
├── docker-compose.yml   # local infrastructure: PostgreSQL+PostGIS, Redis, MinIO
└── docs/adr/   # architecture decision records
```

## Prerequisites

- Docker Desktop (for local PostgreSQL+PostGIS, Redis, MinIO)
- Python 3.13.x
- [uv](https://docs.astral.sh/uv/) for Python dependency management
- Node.js 22.x LTS
- A Supabase project (for Supabase Auth) - only needed for real login; most backend
  development can proceed without one using the seed script below

## Local development workflow

Infrastructure runs in Docker; the API and worker run natively via `uv run` for fast
iteration (`docker-compose.yml` intentionally only defines infrastructure - see its
top-of-file comment).

### 1. Start infrastructure

```bash
docker compose up -d
```

This starts PostgreSQL+PostGIS on `localhost:5432`, Redis on `localhost:6379`, and a
MinIO S3-compatible object store on `localhost:9000` (console on `:9001`).

### 2. Configure the backend

```bash
cd backend
cp .env.example .env
# Edit .env: at minimum set SUPABASE_URL / SUPABASE_JWKS_URL to your Supabase project
# if you intend to exercise real authentication; the defaults work for infra-only testing.
uv sync
```

### 3. Run database migrations

Migrations run with the elevated `MIGRATIONS_DATABASE_URL` role (never the app's own
least-privilege `app_user`, which they create) - see `ARCHITECTURE.md` §13.

```bash
uv run alembic upgrade head
```

### 4. Bootstrap a development organization

There is no self-serve "create my first organization" API endpoint by design (see the
docstring in `backend/scripts/seed_dev_org.py`) - the very first tenant is always
provisioned outside the normal RLS-scoped request path, the same way a real deployment
would onboard a new customer.

```bash
uv run python scripts/seed_dev_org.py --user-id <your-supabase-user-uuid> --email you@example.com
```

Find `<your-supabase-user-uuid>` by logging into the frontend once (it's the Supabase
Auth user id / JWT `sub` claim) or from the Supabase dashboard's Auth > Users table.

### 4b. Optional: fill it with a demo dossier

For showing the platform to an operator or partner: four demo customers,
properties and jobs built from real DJI Agras and XAG exports plus
synthetic files (one of them a Dutch parcel with generated DJI flights),
run through the real pipeline, each with a prefilled Application record.
Needs the infrastructure from step 1 running. Safe to run twice - existing
demo jobs are skipped.

```bash
uv run python scripts/seed_demo_data.py --org-slug demo --user-id <your-supabase-user-uuid>
# all 19 DJI demo flights instead of the 3 in fixtures/:
uv run python scripts/seed_demo_data.py --org-slug demo --user-id <uuid> --dji-source "path/to/Demo DJI Flight Logs.zip"
```

### 4c. Optional: synthetic flights over real Dutch parcels

`scripts/generate_synthetic_flights.py` downloads BRP parcels (RVO via PDOK,
public domain) for a bounding box and writes plausible spraying jobs over
them in the verified DJI AGMS and XAG formats, plus a `manifest.json` with
the ground truth. Every file is marked synthetic. Good for demos on a
recognisable parcel; no substitute for real exports.

```bash
uv run python scripts/generate_synthetic_flights.py brp --bbox 5.70,52.53,5.78,52.57 --limit 3 --out percelen.geojson
uv run python scripts/generate_synthetic_flights.py generate --parcels percelen.geojson --out synthetische-vluchten
# or use the first of those parcels for the Dutch demo job:
uv run python scripts/seed_demo_data.py --org-slug demo --user-id <uuid> --parcels percelen.geojson
```

### 5. Run the API and worker

```bash
uv run uvicorn app.main:app --reload
uv run celery -A app.worker worker --loglevel=info   # separate terminal; solo pool on Windows (app/worker.py)
```

API docs at `http://localhost:8000/docs` (development only - disabled when
`APP_ENV=production`, per `SECURITY.md` §19).

### 6. Run the frontend

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

## Local Supabase Auth (real authenticated browser testing)

Steps 1-6 above are enough for backend/frontend development and the automated
test suites (which mock authentication independently). To actually log in
through the real frontend and exercise the full authenticated flow in a
browser, you need a real Supabase Auth instance to authenticate against - by
default `.env.example`/`.env` point at `http://127.0.0.1:54321`, the local
Supabase stack below, not a real hosted project.

This runs Supabase's official local development stack (`supabase start`) for
**Auth only** - its own bundled Postgres is Auth's private internal user
store, never touched by this platform's own migrations or queries; this
platform's system of record stays `docker-compose.yml`'s own `postgres`
service, completely unrelated. See
`docs/adr/0003-local-supabase-auth.md` for the full reasoning and alternatives
considered.

### 1. Install the CLI and start the stack

```bash
npm install               # from the repo root - installs the Supabase CLI
                           # (pinned in the root package.json) as a local
                           # devDependency, not a global install
npx supabase gen signing-key --algorithm ES256 --append
                           # generates supabase/signing_keys.json (gitignored,
                           # never commit it - SECURITY.md §7). Requires an
                           # empty `[]` file to already exist the very first
                           # time: `echo [] > supabase/signing_keys.json`
npx supabase start
```

The first run downloads several Docker images and can take a few minutes.
`supabase start` prints `API_URL`, `ANON_KEY` and `SERVICE_ROLE_KEY` when it
finishes (re-print them any time with `npx supabase status`).

### 2. Configure the backend and frontend to use it

`backend/.env.example` already defaults `SUPABASE_URL` /
`SUPABASE_JWKS_URL` to the local stack (`http://127.0.0.1:54321`, with
`/auth/v1/.well-known/jwks.json` appended for the JWKS URL) - no change
needed if your `backend/.env` was copied from the current example.

`frontend/.env.local` needs the real, locally-generated values (unique per
developer's signing key, so there is no fixed value to ship in the example
file):

```bash
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321
NEXT_PUBLIC_SUPABASE_ANON_KEY=<ANON_KEY from `npx supabase status`>
```

### 3. Create a test user and organization

```bash
# Sign up a real local user via Supabase Auth's own REST API (this creates a
# real session; email confirmation is disabled in supabase/config.toml for
# local dev, so this works immediately with no inbox to check):
curl -X POST http://127.0.0.1:54321/auth/v1/signup \
  -H "apikey: <ANON_KEY>" -H "Content-Type: application/json" \
  -d '{"email":"operator@example.com","password":"testpassword123"}'
# The response's user.id is the Supabase user id (JWT `sub`) - use it below:

cd backend
uv run python scripts/seed_dev_org.py --user-id <that id> --email operator@example.com
```

Now sign in at `http://localhost:3000/login` with that email/password.

### Stopping / resetting

```bash
npx supabase stop          # stops the containers, keeps local data
npx supabase stop --no-backup  # also wipes the local Auth user store
```

`docker-compose.yml`'s own services (Postgres/Redis/MinIO) are managed
separately via `docker compose down`, as before - stopping Supabase never
affects this platform's own data.

## Tests and quality checks

```bash
cd backend
uv run ruff check .
uv run pytest              # unit tests always run; integration tests auto-skip
                            # if PostgreSQL isn't reachable (see tests/integration/conftest.py)

cd frontend
npm run lint
npm run typecheck
npm run test               # Vitest + React Testing Library - component/unit
                            # tests only, no live backend or browser needed
npm run build
```

## Containerized deployment

`backend/Dockerfile` builds a single image used for both the API (`uvicorn app.main:app`)
and Celery workers (`celery -A app.worker worker`) - same codebase, different process
(`ARCHITECTURE.md` §6, §17). Production wiring (which registry, which orchestrator, TLS
termination, etc.) is deliberately not hard-coded here (`ARCHITECTURE.md` §31).
