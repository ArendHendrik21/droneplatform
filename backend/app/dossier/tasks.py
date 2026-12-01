"""The organization export task (docs/adr/0019-organization-export.md)."""

import asyncio
import os
import tempfile
import uuid
from datetime import UTC, datetime

import structlog

from app.audit.service import record_audit_event
from app.dossier import organization as organization_export
from app.dossier.models import OrganizationExport, OrganizationExportStatus
from app.shared.db import engine as shared_engine
from app.shared.db import tenant_session
from app.shared.storage import StorageService
from app.worker import celery_app

logger = structlog.get_logger(__name__)


async def _run_organization_export(export_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    storage = StorageService()
    handle, path = tempfile.mkstemp(suffix=".zip")
    os.close(handle)
    try:
        async with tenant_session(organization_id) as session:
            export = await session.get(OrganizationExport, export_id)
            if export is None or export.status != OrganizationExportStatus.PENDING:
                logger.info("organization_export_skipped", export_id=str(export_id))
                return
            manifest = await organization_export.write_organization(
                session, organization_id, path, storage=storage
            )

        digest = organization_export.sha256_of(path)
        size = os.path.getsize(path)
        stamp = datetime.now(UTC).strftime("%Y%m%d")
        key = storage.generate_storage_key(
            organization_id=organization_id, category="exports", filename=f"organization-export-{stamp}.zip"
        )
        with open(path, "rb") as fileobj:
            storage.upload(key=key, fileobj=fileobj, content_type="application/zip")

        summary = organization_export.summary(manifest)
        async with tenant_session(organization_id) as session:
            export = await session.get(OrganizationExport, export_id)
            export.status = OrganizationExportStatus.READY
            export.finished_at = datetime.now(UTC)
            export.storage_key = key
            export.sha256 = digest
            export.size_bytes = size
            export.summary = summary
            await record_audit_event(
                session,
                organization_id=organization_id,
                actor_user_id=None,
                event_type="organization_export.ready",
                entity_type="organization_export",
                entity_id=export_id,
                detail={"sha256": digest, "size_bytes": size, **summary},
            )
        logger.info("organization_export_ready", export_id=str(export_id))
    except Exception as exc:  # noqa: BLE001 - recorded on the export, then re-raised
        logger.exception("organization_export_failed", export_id=str(export_id))
        async with tenant_session(organization_id) as session:
            export = await session.get(OrganizationExport, export_id)
            if export is not None and export.status == OrganizationExportStatus.PENDING:
                export.status = OrganizationExportStatus.FAILED
                export.finished_at = datetime.now(UTC)
                export.error = type(exc).__name__
        raise
    finally:
        if os.path.exists(path):
            os.remove(path)


async def _run_and_release_pool(export_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    # Each Celery task gets a fresh event loop; the pool must not carry
    # connections across loops (as app.reports.tasks).
    try:
        await _run_organization_export(export_id, organization_id)
    finally:
        await shared_engine.dispose()


@celery_app.task(name="dossier.organization_export")
def organization_export_task(export_id: str, organization_id: str) -> None:
    asyncio.run(_run_and_release_pool(uuid.UUID(export_id), uuid.UUID(organization_id)))
