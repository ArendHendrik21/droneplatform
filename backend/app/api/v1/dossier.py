"""One list of a job's files, the original flight source files, the
complete job dossier as a ZIP, and the export of the whole organization
(PROJECT_SPEC.md §16, §22; docs/adr/0018-job-dossier.md,
docs/adr/0019-organization-export.md)."""

import hashlib
import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from botocore.exceptions import ClientError
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.dossier import export
from app.dossier.files import FileKind, list_files
from app.dossier.models import OrganizationExport, OrganizationExportStatus
from app.dossier.tasks import organization_export_task
from app.flights.ingestion.models import FlightSourceFile
from app.jobs.models import Job
from app.organizations.models import Organization
from app.shared.db import get_db_session
from app.shared.storage import StorageService
from app.users.models import OrganizationRole

router = APIRouter(tags=["dossier"])

# Where the operator's browser downloads each kind (frontend proxy routes).
_HREF = {
    FileKind.FLIGHT_SOURCE: "/api/flight-source-files/{id}/file",
    FileKind.DOCUMENT: "/api/documents/{id}/file",
    FileKind.OBSERVATION_PHOTO: "/api/observation-photos/{id}/file",
    FileKind.REPORT: "/api/reports/{id}/pdf",
    FileKind.QUOTE: "/api/quotes/{id}/pdf",
    FileKind.INVOICE: "/api/invoices/{id}/pdf",
}


class JobFile(BaseModel):
    kind: FileKind
    id: uuid.UUID
    label: str
    filename: str
    sha256: str
    size_bytes: int | None
    created_at: datetime
    state: str
    note: str | None
    href: str


def attachment(filename: str) -> str:
    """Content-Disposition that survives quotes and non-ASCII names."""
    ascii_name = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in filename)
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


async def _job_or_404(session: AsyncSession, job_id: uuid.UUID) -> Job:
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


@router.get("/jobs/{job_id}/files", response_model=list[JobFile])
async def job_files(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[JobFile]:
    job = await _job_or_404(session, job_id)
    return [
        JobFile(
            kind=f.kind,
            id=f.id,
            label=f.label,
            filename=f.filename,
            sha256=f.sha256,
            size_bytes=f.size_bytes,
            created_at=f.created_at,
            state=f.state,
            note=f.note,
            href=_HREF[f.kind].format(id=f.id),
        )
        for f in await list_files(session, job)
    ]


@router.get("/flight-source-files/{source_file_id}/file")
async def download_flight_source_file(
    source_file_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """The original upload, unchanged (SECURITY.md §13), after checking it
    against the checksum recorded at upload."""
    source = await session.get(FlightSourceFile, source_file_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source file not found")
    try:
        content = StorageService().download(key=source.storage_key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") not in ("NoSuchKey", "404"):
            raise
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="The stored file was not found"
        ) from exc
    if hashlib.sha256(content).hexdigest() != source.sha256_checksum:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The stored file does not match its checksum",
        )
    return Response(
        content=content,
        media_type=source.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": attachment(source.original_filename),
            "X-Content-SHA256": source.sha256_checksum,
        },
    )


@router.get("/jobs/{job_id}/dossier.zip")
async def download_dossier(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    job = await _job_or_404(session, job_id)
    organization = await session.get(Organization, context.organization_id)
    content, manifest = await export.build(session, job, organization=organization, storage=StorageService())
    left_out = [f["id"] for f in manifest["files"] if not f["included"]]
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="job.dossier_exported",
        entity_type="job",
        entity_id=job.id,
        detail={
            "files": len(manifest["files"]),
            "files_left_out": left_out,
            "sha256": hashlib.sha256(content).hexdigest(),
        },
    )
    return Response(
        content=content,
        media_type="application/zip",
        headers={
            "Content-Disposition": attachment(export.dossier_filename(job, datetime.now(UTC))),
            "Cache-Control": "no-store",
        },
    )


# --- organization export ---------------------------------------------------------

# Everything the organization holds, members and audit log included: the
# same roles that manage the organization's settings.
_EXPORT_ROLES = frozenset({OrganizationRole.OWNER, OrganizationRole.ADMINISTRATOR})


def require_export_role(context: RequestContext = Depends(require_staff_role)) -> RequestContext:
    if context.role not in _EXPORT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an owner or administrator can export the organization",
        )
    return context


class OrganizationExportResponse(BaseModel):
    id: uuid.UUID
    created_at: datetime
    status: OrganizationExportStatus
    finished_at: datetime | None
    sha256: str | None
    size_bytes: int | None
    summary: dict | None
    error: str | None


def _export_response(export: OrganizationExport) -> OrganizationExportResponse:
    return OrganizationExportResponse(
        id=export.id,
        created_at=export.created_at,
        status=export.status,
        finished_at=export.finished_at,
        sha256=export.sha256,
        size_bytes=export.size_bytes,
        summary=export.summary,
        error=export.error,
    )


def _enqueue_organization_export(export_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    # Runs after the request's transaction has committed, so the worker
    # always finds the export row (as reports).
    organization_export_task.delay(str(export_id), str(organization_id))


@router.post(
    "/organization/exports", response_model=OrganizationExportResponse, status_code=status.HTTP_202_ACCEPTED
)
async def request_organization_export(
    background_tasks: BackgroundTasks,
    context: RequestContext = Depends(require_export_role),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationExportResponse:
    pending = (
        await session.execute(
            select(OrganizationExport).where(OrganizationExport.status == OrganizationExportStatus.PENDING)
        )
    ).scalar_one_or_none()
    if pending is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="An export is already being prepared"
        )
    export = OrganizationExport(
        id=uuid.uuid4(),
        organization_id=context.organization_id,
        requested_by_user_id=context.user_id,
        status=OrganizationExportStatus.PENDING,
    )
    session.add(export)
    await session.flush()
    await session.refresh(export)
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="organization_export.requested",
        entity_type="organization_export",
        entity_id=export.id,
        detail=None,
    )
    background_tasks.add_task(_enqueue_organization_export, export.id, context.organization_id)
    return _export_response(export)


@router.get("/organization/exports", response_model=list[OrganizationExportResponse])
async def list_organization_exports(
    context: RequestContext = Depends(require_export_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[OrganizationExportResponse]:
    rows = (
        (
            await session.execute(
                select(OrganizationExport).order_by(OrganizationExport.created_at.desc()).limit(10)
            )
        )
        .scalars()
        .all()
    )
    return [_export_response(e) for e in rows]


@router.get("/organization/exports/{export_id}/file")
async def download_organization_export(
    export_id: uuid.UUID,
    context: RequestContext = Depends(require_export_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    export = await session.get(OrganizationExport, export_id)
    if export is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export not found")
    if export.status != OrganizationExportStatus.READY or export.storage_key is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The export is not ready")
    content = StorageService().download(key=export.storage_key)
    if hashlib.sha256(content).hexdigest() != export.sha256:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The stored export does not match its checksum",
        )
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="organization_export.downloaded",
        entity_type="organization_export",
        entity_id=export.id,
        detail=None,
    )
    return Response(
        content=content,
        media_type="application/zip",
        headers={
            "Content-Disposition": attachment(
                f"organization-export-{export.created_at.strftime('%Y%m%d')}.zip"
            ),
            "X-Content-SHA256": export.sha256 or "",
            "Cache-Control": "no-store",
        },
    )
