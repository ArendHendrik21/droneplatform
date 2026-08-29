"""Regression test for a real bug found via live browser verification against
a real Celery worker: app.shared.db.engine is a module-level singleton whose
connection pool is shared across every task a worker process ever runs, but
each task gets its own asyncio.run() (a fresh event loop, closed when the
task returns). A connection opened under one task's loop is unusable once
that loop closes - the pool has no way to know this, and blows up with
"Event loop is closed" / "'NoneType' object has no attribute 'send'" trying
to reuse or close it on the very next task. This is not a hypothetical: it
reproduced on every second-and-later task against a real local Postgres,
Redis and Celery worker, fixed by disposing the engine after each task
(app.processing.tasks._run_flight_parse_and_release_pool), mirroring the
same fix tests/conftest.py already applies for pytest's per-test event loops.
"""

from unittest.mock import AsyncMock, patch

import pytest

from app.processing.tasks import _run_flight_parse_and_release_pool


async def test_disposes_the_shared_engine_after_a_successful_run() -> None:
    with (
        patch("app.processing.tasks._run_flight_parse", new=AsyncMock(return_value=None)) as run_mock,
        patch("app.processing.tasks.shared_engine") as engine_mock,
    ):
        engine_mock.dispose = AsyncMock()
        import uuid

        run_id, org_id = uuid.uuid4(), uuid.uuid4()
        await _run_flight_parse_and_release_pool(run_id, org_id)

        run_mock.assert_awaited_once_with(run_id, org_id)
        engine_mock.dispose.assert_awaited_once()


async def test_disposes_the_shared_engine_even_when_the_run_raises() -> None:
    # The pool must be released even on failure/retry - otherwise the very
    # scenario that triggers a retry (an error mid-task) is exactly the case
    # that leaves a stale connection behind for the next task.
    with (
        patch(
            "app.processing.tasks._run_flight_parse",
            new=AsyncMock(side_effect=RuntimeError("boom")),
        ) as run_mock,
        patch("app.processing.tasks.shared_engine") as engine_mock,
    ):
        engine_mock.dispose = AsyncMock()
        import uuid

        run_id, org_id = uuid.uuid4(), uuid.uuid4()
        with pytest.raises(RuntimeError, match="boom"):
            await _run_flight_parse_and_release_pool(run_id, org_id)

        run_mock.assert_awaited_once_with(run_id, org_id)
        engine_mock.dispose.assert_awaited_once()
