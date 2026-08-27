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

### 5. Run the API and worker

```bash
uv run uvicorn app.main:app --reload
uv run celery -A app.worker worker --loglevel=info   # separate terminal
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

## Tests and quality checks

```bash
cd backend
uv run ruff check .
uv run pytest              # unit tests always run; integration tests auto-skip
                            # if PostgreSQL isn't reachable (see tests/integration/conftest.py)

cd frontend
npm run lint
npm run typecheck
npm run build
```

## Containerized deployment

`backend/Dockerfile` builds a single image used for both the API (`uvicorn app.main:app`)
and Celery workers (`celery -A app.worker worker`) - same codebase, different process
(`ARCHITECTURE.md` §6, §17). Production wiring (which registry, which orchestrator, TLS
termination, etc.) is deliberately not hard-coded here (`ARCHITECTURE.md` §31).
