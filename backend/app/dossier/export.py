"""The complete dossier of one job as a ZIP file (PROJECT_SPEC.md §22;
docs/adr/0018-job-dossier.md).

- files/: every stored file of the job (dossier.files), byte for byte as
  stored, each checked against its recorded SHA-256 first. A file that is
  missing or does not match is not put in; the manifest says so.
- data/: every database row that belongs to the job, as JSON (geometry as
  GeoJSON), plus the job's audit log entries. Internal storage keys are left
  out; nothing else is filtered or reworded.
- application-records/: the 2023/564 records in the same JSON and CSV as the
  customer export, without voided records.
- manifest.json: what is in the archive, with checksum, size, state and
  origin of every file.
- README.txt: what the folders hold.

Open formats only, so the dossier can be read without this platform.
"""

import decimal
import enum
import hashlib
import io
import json
import re
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, date, datetime, time

import structlog
from botocore.exceptions import ClientError
from geoalchemy2.elements import WKBElement
from geoalchemy2.shape import to_shape
from shapely.geometry import mapping
from sqlalchemy import inspect, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application_records import service as application_records
from app.application_records.models import ApplicationRecord
from app.audit.models import AuditLogEntry
from app.commercial.models import Invoice, Quote
from app.compliance.models import ComplianceVerification
from app.customers.models import Customer
from app.documents.models import Document
from app.dossier.files import FOLDER, DossierFile, FileKind, list_files
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization.models import Flight, FlightSourceLink, FlightTrackPoint, FlightValueProvenance
from app.jobs.models import Job, JobCompletion
from app.observations.models import Observation
from app.observations.photos import ObservationPhoto
from app.organizations.models import Organization
from app.processing.models import ProcessingRun
from app.properties.models import Property, PropertyBoundary
from app.reports.models import CustomerReport, ReportDelivery
from app.shared.storage import StorageService

logger = structlog.get_logger(__name__)

MANIFEST_VERSION = 1
_INTERNAL_COLUMNS = {"storage_key", "pdf_storage_key"}


def _value(value: object) -> object:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, WKBElement):
        return mapping(to_shape(value))
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _value(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_value(v) for v in value]
    return str(value)


def row(obj: object) -> dict:
    """Every column of a mapped row, as stored, minus internal storage keys."""
    mapper = inspect(obj).mapper
    return {
        column.key: _value(getattr(obj, column.key))
        for column in mapper.column_attrs
        if column.key not in _INTERNAL_COLUMNS
    }


def _safe(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1].strip() or "file"
    return re.sub(r"[^\w.\- ()]+", "_", name)[:150]


def archive_path(file: DossierFile) -> str:
    return f"files/{FOLDER[file.kind]}/{str(file.id)[:8]}-{_safe(file.filename)}"


async def _all(session: AsyncSession, statement) -> list:
    return list((await session.execute(statement)).scalars().all())


async def collect_data(
    session: AsyncSession, job: Job, document_ids: list[uuid.UUID]
) -> dict[str, list[dict]]:
    """The job's rows, table by table. document_ids: the documents in the
    dossier (the job's, the customer's and the organization's that applied)."""
    data: dict[str, list] = {"job": [job]}
    if job.customer_id is not None:
        data["customer"] = await _all(session, select(Customer).where(Customer.id == job.customer_id))
    if job.property_id is not None:
        data["property"] = await _all(session, select(Property).where(Property.id == job.property_id))
        data["property_boundaries"] = await _all(
            session,
            select(PropertyBoundary)
            .where(PropertyBoundary.property_id == job.property_id)
            .order_by(PropertyBoundary.created_at),
        )
    data["flight_source_files"] = await _all(
        session,
        select(FlightSourceFile)
        .where(FlightSourceFile.job_id == job.id)
        .order_by(FlightSourceFile.created_at),
    )
    source_ids = [s.id for s in data["flight_source_files"]]
    data["processing_runs"] = await _all(
        session,
        select(ProcessingRun)
        .where(
            or_(ProcessingRun.job_id == job.id, ProcessingRun.source_file_id.in_(source_ids))
            if source_ids
            else ProcessingRun.job_id == job.id
        )
        .order_by(ProcessingRun.created_at),
    )
    data["flights"] = await _all(
        session, select(Flight).where(Flight.job_id == job.id).order_by(Flight.started_at)
    )
    flight_ids = [f.id for f in data["flights"]]
    data["flight_source_links"] = (
        await _all(session, select(FlightSourceLink).where(FlightSourceLink.source_file_id.in_(source_ids)))
        if source_ids
        else []
    )
    data["flight_track_points"] = (
        await _all(
            session,
            select(FlightTrackPoint)
            .where(FlightTrackPoint.flight_id.in_(flight_ids))
            .order_by(FlightTrackPoint.flight_id, FlightTrackPoint.sequence_index),
        )
        if flight_ids
        else []
    )
    data["application_records"] = await _all(
        session,
        select(ApplicationRecord)
        .where(ApplicationRecord.job_id == job.id)
        .order_by(ApplicationRecord.created_at),
    )
    record_ids = [r.id for r in data["application_records"]]
    provenance_scope = []
    if flight_ids:
        provenance_scope.append(FlightValueProvenance.flight_id.in_(flight_ids))
    if record_ids:
        provenance_scope.append(FlightValueProvenance.application_record_id.in_(record_ids))
    data["value_provenance"] = (
        await _all(session, select(FlightValueProvenance).where(or_(*provenance_scope)))
        if provenance_scope
        else []
    )
    data["documents"] = (
        await _all(
            session, select(Document).where(Document.id.in_(document_ids)).order_by(Document.created_at)
        )
        if document_ids
        else []
    )
    data["observations"] = await _all(
        session, select(Observation).where(Observation.job_id == job.id).order_by(Observation.created_at)
    )
    observation_ids = [o.id for o in data["observations"]]
    data["observation_photos"] = (
        await _all(
            session,
            select(ObservationPhoto)
            .where(ObservationPhoto.observation_id.in_(observation_ids))
            .order_by(ObservationPhoto.created_at),
        )
        if observation_ids
        else []
    )
    data["quotes"] = await _all(
        session, select(Quote).where(Quote.job_id == job.id).order_by(Quote.created_at)
    )
    data["invoices"] = await _all(
        session, select(Invoice).where(Invoice.job_id == job.id).order_by(Invoice.created_at)
    )
    data["customer_reports"] = await _all(
        session,
        select(CustomerReport).where(CustomerReport.job_id == job.id).order_by(CustomerReport.version),
    )
    data["report_deliveries"] = await _all(
        session,
        select(ReportDelivery).where(ReportDelivery.job_id == job.id).order_by(ReportDelivery.created_at),
    )
    data["job_completions"] = await _all(
        session,
        select(JobCompletion).where(JobCompletion.job_id == job.id).order_by(JobCompletion.created_at),
    )
    data["compliance_verifications"] = await _all(
        session,
        select(ComplianceVerification)
        .where(ComplianceVerification.job_id == job.id)
        .order_by(ComplianceVerification.created_at),
    )

    entity_ids = {obj.id for rows in data.values() for obj in rows if hasattr(obj, "id")}
    data["audit_log"] = await _all(
        session,
        select(AuditLogEntry)
        .where(AuditLogEntry.entity_id.in_(entity_ids))
        .order_by(AuditLogEntry.created_at),
    )
    return {name: [row(obj) for obj in rows] for name, rows in data.items()}


README = """Job dossier export

This archive holds everything the platform stores for one job, in open
formats, so it can be read without the platform.

manifest.json          What is in the archive. For every file: its path here,
                       SHA-256, size, state and where it came from. A file
                       that could not be read back or did not match its
                       recorded checksum is listed with "included": false and
                       the reason; it is not in the archive.
files/                 The stored files, byte for byte as uploaded or
                       generated: flight source files, documents, observation
                       photos, report, quote and invoice PDFs.
data/*.json            Every database row of the job, table by table, as
                       stored. Geometry is GeoJSON (WGS 84). Missing values
                       are null, never zero.
data/audit_log.json    Audit log entries about the job and everything in it.
application-records/   The treatment records (EU Regulation 2023/564) in JSON
                       and CSV, as in the customer export (voided records and
                       the applicator's name left out). The full rows,
                       including voided ones, are in data/.

Verify a file: compute its SHA-256 and compare it with manifest.json.
"""


Put = Callable[[str, bytes], None]


def zip_writer(archive: zipfile.ZipFile, at: datetime) -> Put:
    stamp = at.timetuple()[:6]

    def put(path: str, content: bytes) -> None:
        info = zipfile.ZipInfo(path, date_time=stamp)
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, content)

    return put


def file_entry(file: DossierFile, path: str) -> dict:
    return {
        "path": path,
        "kind": file.kind.value,
        "id": str(file.id),
        "label": file.label,
        "original_filename": file.filename,
        "sha256": file.sha256,
        "size_bytes": file.size_bytes,
        "stored_at": file.created_at.isoformat(),
        "state": file.state,
        "note": file.note,
    }


def put_checked_file(put: Put, storage: StorageService, file: DossierFile, path: str) -> dict:
    """Puts the stored file at path after checking its checksum; returns its
    manifest entry, with "included": false and the reason when it could not."""
    entry = file_entry(file, path)
    try:
        content = storage.download(key=file.storage_key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") not in ("NoSuchKey", "404"):
            raise
        logger.warning("dossier_file_missing", file_id=str(file.id), kind=file.kind.value)
        return {**entry, "included": False, "reason": "not found in storage"}
    if hashlib.sha256(content).hexdigest() != file.sha256:
        logger.warning("dossier_file_checksum_mismatch", file_id=str(file.id), kind=file.kind.value)
        return {**entry, "included": False, "reason": "stored file does not match its recorded checksum"}
    put(path, content)
    return {**entry, "size_bytes": len(content), "included": True}


def put_json(put: Put, path: str, value: object) -> None:
    put(path, json.dumps(value, ensure_ascii=False, indent=2).encode())


async def write_job(
    session: AsyncSession,
    job: Job,
    put: Put,
    *,
    storage: StorageService,
    generated_at: datetime,
    prefix: str = "",
) -> dict:
    """Writes one job's dossier under prefix; returns its manifest part."""
    files = await list_files(session, job)
    data = await collect_data(session, job, [f.id for f in files if f.kind is FileKind.DOCUMENT])
    records = await _all(
        session,
        select(ApplicationRecord)
        .where(ApplicationRecord.job_id == job.id, ApplicationRecord.voided_at.is_(None))
        .order_by(ApplicationRecord.application_date.asc().nullslast(), ApplicationRecord.created_at.asc()),
    )
    provenance = await application_records.latest_provenance(session, [r.id for r in records])
    customer = await session.get(Customer, job.customer_id) if job.customer_id else None
    prop = await session.get(Property, job.property_id) if job.property_id else None

    manifest_files = [put_checked_file(put, storage, file, prefix + archive_path(file)) for file in files]
    for name, rows in data.items():
        put_json(put, f"{prefix}data/{name}.json", rows)
    put_json(
        put,
        f"{prefix}application-records/application-records.json",
        application_records.build_export_json(
            application_records.ExportContext(
                job_reference=job.reference,
                customer_name=customer.name if customer else None,
                property_name=prop.name if prop else None,
                generated_at=generated_at,
            ),
            records,
            provenance,
        ),
    )
    put(
        f"{prefix}application-records/application-records.csv",
        application_records.build_export_csv(records, provenance).encode(),
    )
    return {
        "job": {"id": str(job.id), "reference": job.reference},
        "files": manifest_files,
        "data_tables": {name: len(rows) for name, rows in data.items()},
    }


async def build(
    session: AsyncSession, job: Job, *, organization: Organization | None, storage: StorageService
) -> tuple[bytes, dict]:
    """One job's dossier as ZIP bytes, and its manifest."""
    generated_at = datetime.now(UTC)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        put = zip_writer(archive, generated_at)
        part = await write_job(session, job, put, storage=storage, generated_at=generated_at)
        manifest = {
            "manifest_version": MANIFEST_VERSION,
            "generated_at": generated_at.isoformat(),
            "organization": {
                "id": str(job.organization_id),
                "name": organization.name if organization else None,
            },
            **part,
        }
        put_json(put, "manifest.json", manifest)
        put("README.txt", README.encode())
    return buffer.getvalue(), manifest


def dossier_filename(job: Job, at: datetime) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", job.reference.lower()).strip("-") or "job"
    return f"dossier-{slug}-{at.strftime('%Y%m%d')}.zip"
