"""Every stored file of one job in one list (PROJECT_SPEC.md §16, §22;
docs/adr/0018-job-dossier.md).

Uploaded documents, flight source files, observation photos and the PDFs the
platform generated (reports, quotes, invoices). Each entry carries the
checksum recorded when the file was stored; the storage key stays internal.
"""

import enum
import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.commercial.models import Invoice, Quote
from app.documents.models import VALIDITY_KINDS, Document
from app.flights.ingestion.models import FlightSourceFile
from app.jobs import completion
from app.jobs.models import Job
from app.observations.models import Observation
from app.observations.photos import ObservationPhoto
from app.reports.models import CustomerReport


class FileKind(enum.StrEnum):
    FLIGHT_SOURCE = "flight_source"
    DOCUMENT = "document"
    OBSERVATION_PHOTO = "observation_photo"
    REPORT = "report"
    QUOTE = "quote"
    INVOICE = "invoice"


FOLDER = {
    FileKind.FLIGHT_SOURCE: "flight-sources",
    FileKind.DOCUMENT: "documents",
    FileKind.OBSERVATION_PHOTO: "photos",
    FileKind.REPORT: "reports",
    FileKind.QUOTE: "quotes",
    FileKind.INVOICE: "invoices",
}


@dataclass(frozen=True)
class DossierFile:
    kind: FileKind
    id: uuid.UUID
    label: str
    filename: str
    sha256: str
    size_bytes: int | None
    created_at: datetime
    # "current", or why not: "superseded", "withdrawn", "credited".
    state: str
    note: str | None
    storage_key: str


async def _days(session: AsyncSession, job: Job) -> list[date]:
    days, _ = await completion.flight_days(session, job)
    if not days and job.planned_date is not None:
        return [job.planned_date]
    return days


async def list_files(session: AsyncSession, job: Job) -> list[DossierFile]:
    files: list[DossierFile] = []

    for source in (
        (
            await session.execute(
                select(FlightSourceFile)
                .where(FlightSourceFile.job_id == job.id)
                .order_by(FlightSourceFile.created_at)
            )
        )
        .scalars()
        .all()
    ):
        files.append(
            DossierFile(
                kind=FileKind.FLIGHT_SOURCE,
                id=source.id,
                label=source.original_filename,
                filename=source.original_filename,
                sha256=source.sha256_checksum,
                size_bytes=source.size_bytes,
                created_at=source.created_at,
                state="current",
                note="duplicate upload" if source.duplicate_of_file_id else None,
                storage_key=source.storage_key,
            )
        )

    # The job's own documents, the customer's, and the organization's
    # permits, registrations, certificates and insurance valid on the job's
    # days (all versions, so the dossier shows which one applied).
    days = await _days(session, job)
    scope = [Document.job_id == job.id]
    if job.customer_id is not None:
        scope.append((Document.customer_id == job.customer_id) & Document.job_id.is_(None))
    organization_scope = (
        Document.customer_id.is_(None) & Document.job_id.is_(None) & Document.kind.in_(VALIDITY_KINDS)
    )
    if days:
        organization_scope = (
            organization_scope
            & (Document.valid_from.is_(None) | (Document.valid_from <= days[-1]))
            & (Document.valid_until.is_(None) | (Document.valid_until >= days[0]))
        )
    else:
        organization_scope = (
            organization_scope & Document.superseded_by_id.is_(None) & Document.withdrawn_at.is_(None)
        )
    scope.append(organization_scope)
    for document in (
        (await session.execute(select(Document).where(or_(*scope)).order_by(Document.created_at)))
        .scalars()
        .all()
    ):
        state = (
            "withdrawn" if document.withdrawn_at else "superseded" if document.superseded_by_id else "current"
        )
        where = "job" if document.job_id else "customer" if document.customer_id else "organization"
        files.append(
            DossierFile(
                kind=FileKind.DOCUMENT,
                id=document.id,
                label=document.title,
                filename=document.original_filename,
                sha256=document.sha256_checksum,
                size_bytes=document.size_bytes,
                created_at=document.created_at,
                state=state,
                note=f"{document.kind.value}, {where}",
                storage_key=document.storage_key,
            )
        )

    photos = (
        await session.execute(
            select(ObservationPhoto)
            .join(Observation, Observation.id == ObservationPhoto.observation_id)
            .where(Observation.job_id == job.id)
            .order_by(ObservationPhoto.created_at)
        )
    ).scalars()
    for photo in photos:
        files.append(
            DossierFile(
                kind=FileKind.OBSERVATION_PHOTO,
                id=photo.id,
                label=photo.caption or photo.original_filename,
                filename=photo.original_filename,
                sha256=photo.sha256_checksum,
                size_bytes=photo.size_bytes,
                created_at=photo.created_at,
                state="withdrawn" if photo.withdrawn_at else "current",
                note=None,
                storage_key=photo.storage_key,
            )
        )

    for report in (
        (
            await session.execute(
                select(CustomerReport)
                .where(CustomerReport.job_id == job.id, CustomerReport.pdf_storage_key.is_not(None))
                .order_by(CustomerReport.version)
            )
        )
        .scalars()
        .all()
    ):
        files.append(
            DossierFile(
                kind=FileKind.REPORT,
                id=report.id,
                label=f"Customer report version {report.version}",
                filename=f"report-v{report.version}.pdf",
                sha256=report.pdf_sha256 or "",
                size_bytes=report.pdf_size_bytes,
                created_at=report.generated_at or report.created_at,
                state="current",
                note=None,
                storage_key=report.pdf_storage_key or "",
            )
        )

    for model, kind, word in ((Quote, FileKind.QUOTE, "Quote"), (Invoice, FileKind.INVOICE, "Invoice")):
        for document in (
            (
                await session.execute(
                    select(model)
                    .where(model.job_id == job.id, model.pdf_storage_key.is_not(None))
                    .order_by(model.created_at)
                )
            )
            .scalars()
            .all()
        ):
            label = word
            if kind is FileKind.INVOICE and document.credits_invoice_id is not None:
                label = "Credit invoice"
            files.append(
                DossierFile(
                    kind=kind,
                    id=document.id,
                    label=f"{label} {document.number}",
                    filename=f"{document.number}.pdf",
                    sha256=document.pdf_sha256 or "",
                    size_bytes=None,
                    created_at=document.created_at,
                    state="current",
                    note=document.status.value,
                    storage_key=document.pdf_storage_key or "",
                )
            )
    return files
