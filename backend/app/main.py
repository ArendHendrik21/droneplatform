import logging
import sys
import uuid

import structlog
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.application_records import router as application_records_router
from app.api.v1.attention import router as attention_router
from app.api.v1.calendar_feeds import router as calendar_feeds_router
from app.api.v1.commercial import router as commercial_router
from app.api.v1.compliance import router as compliance_router
from app.api.v1.customers import router as customers_router
from app.api.v1.documents import router as documents_router
from app.api.v1.dossier import router as dossier_router
from app.api.v1.flights import router as flights_router
from app.api.v1.intake import router as intake_router
from app.api.v1.job_completion import router as job_completion_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.me import router as me_router
from app.api.v1.observation_photos import router as observation_photos_router
from app.api.v1.observations import router as observations_router
from app.api.v1.organization import router as organization_router
from app.api.v1.properties import router as properties_router
from app.api.v1.reports import router as reports_router
from app.config.settings import get_settings
from app.shared.db import engine

settings = get_settings()


def _configure_logging() -> None:
    # Structured (JSON) logs from the API and Celery workers alike
    # (ARCHITECTURE.md §25). Never logs secrets, tokens, or full file contents.
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=settings.log_level)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(settings.log_level)),
        logger_factory=structlog.PrintLoggerFactory(),
    )


_configure_logging()
logger = structlog.get_logger(__name__)

app = FastAPI(
    title="Drone Operations Platform API",
    version="0.1.0",
    # Never enabled in production (SECURITY.md §19) - interactive docs are a
    # development convenience, not a production surface.
    docs_url="/docs" if not settings.is_production else None,
    redoc_url=None,
    debug=settings.debug,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Organization-Id", "X-Request-Id"],
)


@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)
    response = await call_next(request)
    response.headers["X-Request-Id"] = request_id
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # SECURITY.md §16: never return stack traces or internal details to the client.
    logger.error("unhandled_exception", path=request.url.path, error=str(exc), exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal error occurred."},
    )


@app.get("/healthz", tags=["observability"])
async def healthz() -> dict:
    return {"status": "ok"}


@app.get("/readyz", tags=["observability"])
async def readyz() -> JSONResponse:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("readiness_check_failed", error=str(exc))
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content={"status": "not_ready"})
    return JSONResponse(status_code=status.HTTP_200_OK, content={"status": "ready"})


app.include_router(jobs_router, prefix="/api/v1")
app.include_router(flights_router, prefix="/api/v1")
app.include_router(me_router, prefix="/api/v1")
app.include_router(customers_router, prefix="/api/v1")
app.include_router(properties_router, prefix="/api/v1")
app.include_router(application_records_router, prefix="/api/v1")
app.include_router(organization_router, prefix="/api/v1")
app.include_router(reports_router, prefix="/api/v1")
app.include_router(observations_router, prefix="/api/v1")
app.include_router(commercial_router, prefix="/api/v1")
app.include_router(job_completion_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(compliance_router, prefix="/api/v1")
app.include_router(intake_router, prefix="/api/v1")
app.include_router(observation_photos_router, prefix="/api/v1")
app.include_router(attention_router, prefix="/api/v1")
app.include_router(calendar_feeds_router, prefix="/api/v1")
app.include_router(dossier_router, prefix="/api/v1")
