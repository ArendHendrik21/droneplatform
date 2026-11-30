"""The active organization's own settings: time zone (alembic 0011) and the
billing details printed on quotes and invoices (alembic 0017). Name and slug
stay with provisioning (scripts/seed_dev_org.py)."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.organizations.models import Organization
from app.organizations.time_zone import InvalidTimeZoneError, validate_time_zone
from app.shared.db import get_db_session
from app.users.models import OrganizationRole

router = APIRouter(prefix="/organization", tags=["organization"])

# Changing how every future record's local date is derived is an
# administrative act (SECURITY.md §6: explicit permissions).
_SETTINGS_ROLES = frozenset({OrganizationRole.OWNER, OrganizationRole.ADMINISTRATOR})


BILLING_FIELDS = (
    "legal_name",
    "address_line",
    "postal_code",
    "city",
    "country_code",
    "kvk_number",
    "vat_number",
    "iban",
    "payment_term_days",
)


class OrganizationResponse(BaseModel):
    id: str
    name: str
    time_zone: str
    can_edit_settings: bool
    legal_name: str | None = None
    address_line: str | None = None
    postal_code: str | None = None
    city: str | None = None
    country_code: str | None = None
    kvk_number: str | None = None
    vat_number: str | None = None
    iban: str | None = None
    payment_term_days: int = 14
    uas_registration_country: str | None = None


class OrganizationUpdateRequest(BaseModel):
    time_zone: str | None = None
    legal_name: str | None = Field(default=None, max_length=200)
    address_line: str | None = Field(default=None, max_length=300)
    postal_code: str | None = Field(default=None, max_length=20)
    city: str | None = Field(default=None, max_length=100)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    kvk_number: str | None = Field(default=None, max_length=20)
    vat_number: str | None = Field(default=None, max_length=20)
    iban: str | None = Field(default=None, max_length=34)
    payment_term_days: int | None = Field(default=None, ge=0, le=120)
    uas_registration_country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")


async def _current(session: AsyncSession, context: RequestContext) -> Organization:
    organization = await session.get(Organization, context.organization_id)
    if organization is None:  # pragma: no cover - the request context resolved it
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return organization


def _response(organization: Organization, context: RequestContext) -> OrganizationResponse:
    return OrganizationResponse(
        id=str(organization.id),
        name=organization.name,
        time_zone=organization.time_zone,
        can_edit_settings=context.role in _SETTINGS_ROLES,
        **{field: getattr(organization, field) for field in BILLING_FIELDS},
        uas_registration_country=organization.uas_registration_country,
    )


@router.get("", response_model=OrganizationResponse)
async def get_organization(
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationResponse:
    return _response(await _current(session, context), context)


@router.patch("", response_model=OrganizationResponse)
async def update_organization(
    payload: OrganizationUpdateRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationResponse:
    """Set the zone for local dates and hours in new Application records
    (existing records keep theirs) and the billing details used on quotes
    and invoices from now on (sent ones keep what they were sent with)."""
    if context.role not in _SETTINGS_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an owner or administrator can change organization settings",
        )
    organization = await _current(session, context)
    changes = payload.model_dump(exclude_unset=True)

    if changes.get("time_zone") is not None:
        try:
            time_zone = validate_time_zone(changes["time_zone"])
        except InvalidTimeZoneError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        previous = organization.time_zone
        if time_zone != previous:
            organization.time_zone = time_zone
            await session.flush()
            await record_audit_event(
                session,
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type="organization.time_zone_changed",
                entity_type="organization",
                entity_id=organization.id,
                detail={"from": previous, "to": time_zone},
            )

    billing = {}
    for field in BILLING_FIELDS:
        if field not in changes:
            continue
        value = changes[field]
        if isinstance(value, str):
            value = value.strip() or None
            if value and field in ("iban", "vat_number", "country_code"):
                value = value.replace(" ", "").upper()
        if field == "payment_term_days" and value is None:
            continue
        if getattr(organization, field) != value:
            billing[field] = value
            setattr(organization, field, value)
    if billing:
        await session.flush()
        await record_audit_event(
            session,
            organization_id=context.organization_id,
            actor_user_id=context.user_id,
            event_type="organization.billing_details_changed",
            entity_type="organization",
            entity_id=organization.id,
            detail={"fields": sorted(billing)},
        )
    if "uas_registration_country" in changes:
        value = (changes["uas_registration_country"] or "").upper() or None
        previous = organization.uas_registration_country
        if value != previous:
            organization.uas_registration_country = value
            await session.flush()
            await record_audit_event(
                session,
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type="organization.uas_registration_country_changed",
                entity_type="organization",
                entity_id=organization.id,
                detail={"from": previous, "to": value},
            )
    return _response(organization, context)
