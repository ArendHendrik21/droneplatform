# CLAUDE.md

Production-grade platform for professional agricultural drone operators.

## Source of truth

These five documents govern every decision. Read the relevant one **before** implementing,
not after. Where this file and a spec disagree, the spec wins.

| Question | Document |
|---|---|
| What must the product do? | `PROJECT_SPEC.md` |
| How is it built? | `ARCHITECTURE.md` |
| How is flight data parsed, normalized, stored? | `FLIGHT_DATA_SPEC.md` |
| What is required for security, tenancy, GDPR? | `SECURITY.md` |
| What must be tested and how? | `TESTING.md` |
| Why was a decision made? | `docs/adr/` |

If a change contradicts a spec, update the spec in the same change and say so in the
commit. Do not silently diverge.

## Non-negotiables

These are the rules most often broken by accident. Full text in the referenced sections.

- **Source data is authoritative; missing data is not zero** (ARCHITECTURE §2.3, §2.4).
  Never render an unavailable value as `0` or an empty string.
- **Authorize on the server, every endpoint, scoped by server-resolved `organization_id`**
  (SECURITY §4, §5; ARCHITECTURE §13). RLS is the second layer, never the only one.
  Never use the Supabase `service_role` for application queries.
- **Never claim an operation is legal** (SECURITY §21, PROJECT_SPEC §6, §7). The system
  signals; the operator decides. Absence of a warning is not permission.
- **Never invent legislation, compliance rules or missing drone data** (SECURITY §23).
- **Preserve original source files unchanged**, with checksum and provenance
  (SECURITY §13; FLIGHT_DATA_SPEC §3).
- **Store SI units; `ha` is a presentation unit only** (ARCHITECTURE §14).
- **Audit tables are append-only at the grant level** (SECURITY §14).
- **Skipped is not completed** (PROJECT_SPEC §23). Record an opt-out as an explicit choice.
- **Schema changes are migrations.** Never fix a schema problem by dropping the database
  or editing tables by hand (TESTING §21).

## Working method

Follow `TESTING.md` §22 for every significant change: read the spec, inspect what exists,
make the smallest reasonable change, add or update tests, run them, review the diff.

Do not perform broad unrelated refactors during a feature unless explicitly asked.
Do not weaken or delete a passing test to make an implementation pass (TESTING §23).

## Environment

Windows with PowerShell as the integrated terminal. Infrastructure runs in Docker;
the API and Celery worker run natively via `uv run`.

```
docker compose up -d                                  # Postgres+PostGIS, Redis, MinIO
cd backend && uv sync && uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run celery -A app.worker worker --loglevel=info     # separate terminal; solo pool on Windows
cd frontend && npm install && npm run dev
```

Checks before committing:

```
cd backend  && uv run ruff check . && uv run pytest
cd frontend && npm run lint && npm run typecheck && npm run test && npm run build
```

Python 3.13.x, Node 22.x LTS, `uv` for Python dependencies. Full setup, including local
Supabase Auth, is in `README.md`.
