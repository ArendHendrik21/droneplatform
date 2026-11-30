"""The checklist for one job (docs/adr/0013-compliance-checklist.md).

Inputs: where the land is (property.location_code), what the work is
(job.work_type) and where the operator is registered
(organization.uas_registration_country). Missing inputs are open points
themselves: without them no rule can be selected, and an empty list must
never read as "nothing to check" (§23).
"""

import enum
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance import rules as register
from app.compliance.models import ComplianceOutcome, ComplianceVerification
from app.jobs.models import Job
from app.organizations.models import Organization
from app.properties.models import Property


class ItemState(enum.StrEnum):
    OPEN = "open"
    VERIFIED = "verified"
    NOT_APPLICABLE = "not_applicable"
    # Verified or set aside against an earlier version of the rule.
    SOURCE_CHANGED = "source_changed"


@dataclass(slots=True)
class Item:
    rule: register.Rule
    state: ItemState
    latest: ComplianceVerification | None


@dataclass(slots=True)
class Checklist:
    location_code: str | None
    work_type: register.WorkType | None
    registration_country: str | None
    missing: list[str]  # inputs that are not set
    country_covered: bool  # False: only EU rules exist for this country yet
    items: list[Item]

    @property
    def open_count(self) -> int:
        return len(self.missing) + sum(
            1 for i in self.items if i.state in (ItemState.OPEN, ItemState.SOURCE_CHANGED)
        )


async def build(session: AsyncSession, job: Job) -> Checklist:
    organization = await session.get(Organization, job.organization_id)
    property_ = await session.get(Property, job.property_id) if job.property_id else None
    location = property_.location_code if property_ else None
    registration = organization.uas_registration_country if organization else None

    missing = []
    if job.property_id is None:
        missing.append("The job has no property, so the location of the work is unknown")
    elif location is None:
        missing.append("The property's country/region is not set")
    if job.work_type is None:
        missing.append("The kind of work is not set")
    if registration is None:
        missing.append("The country of UAS operator registration is not set (Settings)")

    if location is None or job.work_type is None:
        return Checklist(location, job.work_type, registration, missing, False, [])

    applicable = register.applicable(
        location=location, work_type=job.work_type, registration_country=registration
    )
    rows = (
        (
            await session.execute(
                select(ComplianceVerification)
                .where(ComplianceVerification.job_id == job.id)
                .order_by(ComplianceVerification.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    latest: dict[str, ComplianceVerification] = {}
    for row in rows:
        latest.setdefault(row.rule_id, row)

    items = []
    for rule in applicable:
        row = latest.get(rule.id)
        if row is None or row.outcome == ComplianceOutcome.REOPENED:
            state = ItemState.OPEN
        elif row.rule_hash != rule.content_hash:
            state = ItemState.SOURCE_CHANGED
        elif row.outcome == ComplianceOutcome.VERIFIED:
            state = ItemState.VERIFIED
        else:
            state = ItemState.NOT_APPLICABLE
        items.append(Item(rule, state, row))
    country = location.split("-", 1)[0]
    return Checklist(
        location, job.work_type, registration, missing, country in register.COVERED_COUNTRIES, items
    )
