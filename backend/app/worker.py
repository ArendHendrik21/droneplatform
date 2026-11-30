"""Celery application entrypoint (ARCHITECTURE.md §6, §17). Started as
`celery -A app.worker worker`, a separate process from the FastAPI app but the
same codebase/image.
"""

from celery import Celery

from app.config.settings import get_settings

settings = get_settings()

celery_app = Celery("drone_platform")
celery_app.conf.update(
    broker_url=settings.celery_broker_url,
    # Not used as a source of truth (ARCHITECTURE.md §17) - ProcessingRun rows
    # in PostgreSQL are authoritative; this only carries Celery's own plumbing.
    result_backend=settings.celery_result_backend,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
)

celery_app.autodiscover_tasks(["app.processing", "app.reports", "app.commercial"])
