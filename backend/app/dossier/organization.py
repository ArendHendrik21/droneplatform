"""The whole organization's dossier as one ZIP (PROJECT_SPEC.md §22;
docs/adr/0019-organization-export.md).

jobs/<reference>-<id>/ holds each job's dossier exactly as the job export
does (ADR 0018). Around it: the organization, its members, customers,
properties with every boundary version, documents not on a job with their
files, observations not on a job with their photos, and the complete audit
log. Built in a background task into a temporary file, then stored.
"""

import hashlib
import re
import uuid
import zipfile
from datetime import UTC, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLogEntry
from app.customers.models import Customer
from app.documents.models import CalendarFeed, Document
from app.dossier.export import (
    MANIFEST_VERSION,
    _all,
    archive_path,
    put_checked_file,
    put_json,
    row,
    write_job,
    zip_writer,
)
from app.dossier.files import document_file, photo_file
from app.jobs.models import Job
from app.observations.models import Observation
from app.observations.photos import ObservationPhoto
from app.organizations.models import Organization
from app.properties.models import Property, PropertyBoundary
from app.shared.storage import StorageService
from app.users.models import OrganizationMember

logger = structlog.get_logger(__name__)

README = """Organization export

Everything the platform stores for this organization, in open formats, so it
can be read and moved without the platform.

manifest.json        What is in the archive: every file with its path, SHA-256,
                     size and state, and the row count of every data table.
                     A file that could not be read back or did not match its
                     recorded checksum is listed with "included": false and
                     the reason; it is not in the archive.
data/                The organization, members (user id and role),
                     customers, properties (every boundary version, as
                     GeoJSON), documents not on a job, observations not on
                     a job, calendar links (without tokens) and the complete
                     audit log.
files/               The files of documents and photos not on a job.
jobs/<ref>-<id>/     One folder per job, laid out as the job dossier export:
                     files/, data/, application-records/.

Missing values are null, never zero. Verify a file by computing its SHA-256
and comparing it with manifest.json.
"""


def job_folder(job: Job) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", job.reference.lower()).strip("-")[:60] or "job"
    return f"jobs/{slug}-{str(job.id)[:8]}/"


async def write_organization(
    session: AsyncSession, organization_id: uuid.UUID, path: str, *, storage: StorageService
) -> dict:
    """Writes the archive to path; returns its manifest."""
    generated_at = datetime.now(UTC)
    organization = await session.get(Organization, organization_id)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        put = zip_writer(archive, generated_at)
        data: dict[str, list] = {
            "organization": [organization] if organization else [],
            "organization_members": await _all(
                session,
                select(OrganizationMember)
                .where(OrganizationMember.organization_id == organization_id)
                .order_by(OrganizationMember.created_at),
            ),
            "customers": await _all(session, select(Customer).order_by(Customer.created_at)),
            "properties": await _all(session, select(Property).order_by(Property.created_at)),
            "property_boundaries": await _all(
                session,
                select(PropertyBoundary).order_by(PropertyBoundary.property_id, PropertyBoundary.created_at),
            ),
            "documents_not_on_a_job": await _all(
                session, select(Document).where(Document.job_id.is_(None)).order_by(Document.created_at)
            ),
            "observations_not_on_a_job": await _all(
                session,
                select(Observation).where(Observation.job_id.is_(None)).order_by(Observation.created_at),
            ),
            "calendar_feeds": await _all(session, select(CalendarFeed).order_by(CalendarFeed.created_at)),
            "audit_log": await _all(session, select(AuditLogEntry).order_by(AuditLogEntry.created_at)),
        }
        observation_ids = [o.id for o in data["observations_not_on_a_job"]]
        photos = (
            await _all(
                session,
                select(ObservationPhoto)
                .where(ObservationPhoto.observation_id.in_(observation_ids))
                .order_by(ObservationPhoto.created_at),
            )
            if observation_ids
            else []
        )
        data["observation_photos_not_on_a_job"] = photos

        files = [document_file(d) for d in data["documents_not_on_a_job"]] + [photo_file(p) for p in photos]
        manifest_files = [put_checked_file(put, storage, f, archive_path(f)) for f in files]
        tables = {}
        for name, rows in data.items():
            put_json(put, f"data/{name}.json", [row(obj) for obj in rows])
            tables[name] = len(rows)

        jobs_part = []
        for job in await _all(session, select(Job).order_by(Job.created_at)):
            folder = job_folder(job)
            part = await write_job(
                session, job, put, storage=storage, generated_at=generated_at, prefix=folder
            )
            jobs_part.append({"folder": folder, **part})

        manifest = {
            "manifest_version": MANIFEST_VERSION,
            "generated_at": generated_at.isoformat(),
            "organization": {"id": str(organization_id), "name": organization.name if organization else None},
            "files": manifest_files,
            "data_tables": tables,
            "jobs": jobs_part,
        }
        put_json(put, "manifest.json", manifest)
        put("README.txt", README.encode())
    return manifest


def summary(manifest: dict) -> dict:
    """What the export record keeps about an archive."""
    all_files = manifest["files"] + [f for job in manifest["jobs"] for f in job["files"]]
    return {
        "jobs": len(manifest["jobs"]),
        "files": len(all_files),
        "files_left_out": [
            {"id": f["id"], "label": f["label"], "reason": f["reason"]}
            for f in all_files
            if not f["included"]
        ],
    }


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
