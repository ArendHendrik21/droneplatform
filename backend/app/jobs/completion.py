"""What is still open before a job is completed (PROJECT_SPEC.md §18;
docs/adr/0011-job-completion.md).

Each check reads what the dossier actually holds. A check is
- done: the dossier has it;
- skipped: the operator recorded a choice not to (§23), shown as skipped;
- open: something is missing or inconsistent - a warning, never a blocker;
- not_applicable: nothing on the job makes the check meaningful.

Documents are checked for validity only: an organization permit,
registration, certificate or insurance that was not valid on the flight
dates is open. Whether a document is required is not decided here, and the
platform does not check compliance yet (docs/adr/0012): an absent check is
never shown as passed (§23). The compliance checklist (docs/adr/0013) is
done only when every applicable rule is verified or set aside by the
operator.
"""

import enum
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application_records import service as application_records
from app.application_records.models import ApplicationRecord
from app.commercial import service as commercial
from app.commercial.models import Invoice, InvoiceStatus, Quote, QuoteStatus
from app.compliance import service as compliance
from app.documents.models import VALIDITY_KINDS, Document
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization.models import Flight, FlightType
from app.jobs.models import Job
from app.observations.models import Observation, ObservationStatus
from app.processing.models import ProcessingRun, ProcessingRunStatus
from app.reports.models import CustomerReport, CustomerReportStatus, ReportDelivery


class CheckState(enum.StrEnum):
    DONE = "done"
    SKIPPED = "skipped"
    OPEN = "open"
    NOT_APPLICABLE = "not_applicable"


@dataclass(slots=True, frozen=True)
class Check:
    code: str
    label: str
    state: CheckState
    text: str


def _n(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


AREA_DIFFERENCE_CODES = ("quoted_vs_executed", "executed_vs_invoiced", "quoted_vs_invoiced")


async def _flights(session: AsyncSession, job: Job) -> Check:
    flights = (
        (await session.execute(select(Flight.flight_type).where(Flight.job_id == job.id))).scalars().all()
    )
    files = (
        await session.execute(select(FlightSourceFile.id).where(FlightSourceFile.job_id == job.id))
    ).all()
    file_ids = [row[0] for row in files]
    latest: dict = {}
    if file_ids:
        runs = (
            await session.execute(
                select(ProcessingRun.source_file_id, ProcessingRun.status)
                .where(ProcessingRun.source_file_id.in_(file_ids))
                .order_by(ProcessingRun.source_file_id, ProcessingRun.created_at.desc())
            )
        ).all()
        for file_id, run_status in runs:
            latest.setdefault(file_id, run_status)
    failed = sum(1 for s in latest.values() if s == ProcessingRunStatus.FAILED)
    busy = sum(1 for s in latest.values() if s in (ProcessingRunStatus.PENDING, ProcessingRunStatus.RUNNING))

    if failed:
        return Check(
            "flights", "Flight data", CheckState.OPEN, f"{_n(failed, 'file')} could not be processed"
        )
    if busy:
        return Check("flights", "Flight data", CheckState.OPEN, f"{_n(busy, 'file')} still being processed")
    if not flights:
        return Check("flights", "Flight data", CheckState.OPEN, "No flights on this job")
    application = sum(1 for t in flights if t == FlightType.APPLICATION)
    return Check(
        "flights", "Flight data", CheckState.DONE, f"{_n(len(flights), 'flight')}, {application} application"
    )


async def _application_record(session: AsyncSession, job: Job) -> Check:
    label = "Application record"
    has_application = (
        await session.execute(
            select(func.count())
            .select_from(Flight)
            .where(Flight.job_id == job.id, Flight.flight_type == FlightType.APPLICATION)
        )
    ).scalar_one()
    records = (
        (
            await session.execute(
                select(ApplicationRecord).where(
                    ApplicationRecord.job_id == job.id, ApplicationRecord.voided_at.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )
    if records:
        # A record that lacks Annex fields is not complete (docs/BACKLOG.md).
        missing = sorted({field for r in records for field in application_records.completeness(r)[0]})
        if missing:
            incomplete = sum(1 for r in records if application_records.completeness(r)[0])
            fields = ", ".join(f.replace("_", " ") for f in missing)
            return Check(
                "application_record",
                label,
                CheckState.OPEN,
                f"{_n(incomplete, 'record')} with missing fields: {fields}",
            )
        return Check("application_record", label, CheckState.DONE, _n(len(records), "record"))
    if not has_application:
        return Check("application_record", label, CheckState.NOT_APPLICABLE, "No application flights")
    # Whether this application needs a record depends on what was applied;
    # the platform does not decide that (SECURITY.md §21).
    return Check("application_record", label, CheckState.OPEN, "No application record on this job")


async def _observations(session: AsyncSession, job: Job) -> Check:
    label = "Observations"
    statuses = (
        (await session.execute(select(Observation.status).where(Observation.job_id == job.id)))
        .scalars()
        .all()
    )
    if not statuses:
        return Check("observations", label, CheckState.NOT_APPLICABLE, "None on this job")
    proposed = sum(1 for s in statuses if s == ObservationStatus.PROPOSED)
    if proposed:
        return Check("observations", label, CheckState.OPEN, f"{proposed} still proposed, not reviewed")
    return Check("observations", label, CheckState.DONE, f"{len(statuses)} reviewed")


async def _report(session: AsyncSession, job: Job) -> Check:
    label = "Customer report"
    ready = (
        await session.execute(
            select(func.count())
            .select_from(CustomerReport)
            .where(CustomerReport.job_id == job.id, CustomerReport.status == CustomerReportStatus.READY)
        )
    ).scalar_one()
    if not ready:
        return Check("report", label, CheckState.OPEN, "No customer report")
    delivered = (
        await session.execute(
            select(func.count())
            .select_from(ReportDelivery)
            .where(ReportDelivery.job_id == job.id, ReportDelivery.revoked_at.is_(None))
        )
    ).scalar_one()
    if not delivered:
        return Check("report", label, CheckState.OPEN, "Report made but not delivered")
    return Check("report", label, CheckState.DONE, "Delivered")


async def _quote(session: AsyncSession, job: Job) -> Check:
    label = "Quote"
    statuses = set(
        (await session.execute(select(Quote.status).where(Quote.job_id == job.id))).scalars().all()
    )
    if QuoteStatus.ACCEPTED in statuses:
        return Check("quote", label, CheckState.DONE, "Accepted")
    if job.quote_skipped_at is not None:
        return Check("quote", label, CheckState.SKIPPED, f"Skipped: {job.quote_skip_reason}")
    if QuoteStatus.SENT in statuses:
        return Check("quote", label, CheckState.OPEN, "Sent, no answer recorded")
    if QuoteStatus.DECLINED in statuses:
        return Check("quote", label, CheckState.OPEN, "Declined")
    if QuoteStatus.DRAFT in statuses:
        return Check("quote", label, CheckState.OPEN, "Still a draft")
    return Check("quote", label, CheckState.OPEN, "No quote, and no recorded choice to work without one")


async def _invoice(session: AsyncSession, job: Job) -> Check:
    label = "Invoice"
    rows = (
        await session.execute(
            select(Invoice.status, Invoice.credits_invoice_id, Invoice.total_cents).where(
                Invoice.job_id == job.id
            )
        )
    ).all()
    counted = [r for r in rows if r.status in (InvoiceStatus.ISSUED, InvoiceStatus.PAID)]
    ordinary = [r for r in counted if r.credits_invoice_id is None]
    if ordinary and sum(r.total_cents for r in counted) <= 0:
        return Check("invoice", label, CheckState.OPEN, "Fully credited, no invoice remains")
    unpaid = sum(1 for r in ordinary if r.status == InvoiceStatus.ISSUED)
    if unpaid:
        # Completion is about the work; an unpaid invoice is shown, not blocked.
        return Check("invoice", label, CheckState.DONE, f"Issued, {unpaid} not yet paid")
    if ordinary:
        return Check("invoice", label, CheckState.DONE, "Paid")
    if any(r.status == InvoiceStatus.DRAFT for r in rows):
        return Check("invoice", label, CheckState.OPEN, "Still a draft")
    return Check("invoice", label, CheckState.OPEN, "No invoice")


async def _areas(session: AsyncSession, job: Job) -> Check:
    label = "Quoted / executed / invoiced"
    comparison = await commercial.compare(session, job)
    differences = [w["text"] for w in comparison.warnings if w["code"] in AREA_DIFFERENCE_CODES]
    if differences:
        return Check("area_difference", label, CheckState.OPEN, "; ".join(differences))
    legs = [comparison.quoted.area_m2, comparison.executed.area_m2, comparison.invoiced.area_m2]
    if sum(1 for a in legs if a is not None) < 2:
        return Check("area_difference", label, CheckState.NOT_APPLICABLE, "Not enough to compare")
    return Check("area_difference", label, CheckState.DONE, "Within 2%")


_KIND_LABEL = {
    "authorization": "Authorization",
    "operator_registration": "Operator registration",
    "certificate": "Certificate",
    "insurance": "Insurance",
}


async def flight_days(session: AsyncSession, job: Job) -> tuple[list[date], bool]:
    """The job's flight days, and whether any came from a file name only."""
    rows = (
        await session.execute(select(Flight.started_at, Flight.task_metadata).where(Flight.job_id == job.id))
    ).all()
    days_set: set[date] = set()
    unverified = False
    for started_at, metadata in rows:
        if started_at is not None:
            days_set.add(started_at.date())
            continue
        # DJI task files carry the date only in the file name (as the report does).
        stamp = (metadata or {}).get("filename_timestamp")
        if isinstance(stamp, str) and len(stamp) >= 10:
            try:
                days_set.add(date.fromisoformat(stamp[:10]))
                unverified = True
            except ValueError:
                pass
    return sorted(days_set), unverified


async def _documents(session: AsyncSession, job: Job) -> Check:
    label = "Permits, certificates, insurance"
    days, unverified = await flight_days(session, job)
    note = " (flight dates from file names, not verified)" if unverified else ""
    documents = (
        (
            await session.execute(
                select(Document).where(
                    Document.customer_id.is_(None),
                    Document.job_id.is_(None),
                    Document.kind.in_(VALIDITY_KINDS),
                    Document.superseded_by_id.is_(None),
                    Document.withdrawn_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    if not documents:
        return Check("documents", label, CheckState.NOT_APPLICABLE, "None recorded for the organization")
    on_days = "on every flight day"
    if not days and job.planned_date is not None:
        # Nothing flown yet: check against the planned date, so a permit or
        # insurance that runs out before the work shows up beforehand.
        days, note, on_days = [job.planned_date], "", f"on the planned date {job.planned_date.isoformat()}"
    if not days:
        return Check("documents", label, CheckState.NOT_APPLICABLE, "No flight dates to check them against")
    problems = []
    for document in documents:
        name = f"{_KIND_LABEL.get(document.kind.value, document.kind.value)} '{document.title}'"
        if document.valid_until is not None and document.valid_until < days[-1]:
            problems.append(f"{name} valid until {document.valid_until.isoformat()}")
        elif document.valid_from is not None and document.valid_from > days[0]:
            problems.append(f"{name} valid from {document.valid_from.isoformat()}")
    if problems:
        return Check(
            "documents", label, CheckState.OPEN, f"Not valid {on_days}: {'; '.join(problems)}{note}"
        )
    valid_on = "on the flight days" if on_days == "on every flight day" else on_days
    return Check("documents", label, CheckState.DONE, f"{_n(len(documents), 'document')} valid {valid_on}")


async def _compliance(session: AsyncSession, job: Job) -> Check:
    label = "Compliance checklist"
    checklist = await compliance.build(session, job)
    if checklist.missing:
        return Check("compliance", label, CheckState.OPEN, ". ".join(checklist.missing) + ".")
    gaps = []
    if not checklist.country_covered:
        country = (checklist.location_code or "").split("-", 1)[0]
        gaps.append(f"no national rules recorded for {country}, only EU rules checked")
    open_items = [i for i in checklist.items if i.state == compliance.ItemState.OPEN]
    changed = [i for i in checklist.items if i.state == compliance.ItemState.SOURCE_CHANGED]
    if open_items:
        gaps.append(f"{_n(len(open_items), 'rule')} not verified")
    if changed:
        gaps.append(f"{_n(len(changed), 'rule')} changed since verified")
    if gaps:
        return Check("compliance", label, CheckState.OPEN, "; ".join(gaps).capitalize())
    verified = sum(1 for i in checklist.items if i.state == compliance.ItemState.VERIFIED)
    set_aside = len(checklist.items) - verified
    text = f"{verified} verified by the operator"
    if set_aside:
        text += f", {set_aside} marked not applicable"
    return Check("compliance", label, CheckState.DONE, text)


async def evaluate(session: AsyncSession, job: Job) -> list[Check]:
    return [
        await _flights(session, job),
        await _application_record(session, job),
        await _documents(session, job),
        await _compliance(session, job),
        await _observations(session, job),
        await _report(session, job),
        await _quote(session, job),
        await _invoice(session, job),
        await _areas(session, job),
    ]


def open_items(checks: list[Check]) -> list[dict]:
    return [{"code": c.code, "text": f"{c.label}: {c.text}"} for c in checks if c.state == CheckState.OPEN]
