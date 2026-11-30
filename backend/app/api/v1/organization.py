"""The active organization's own settings (alembic 0011). Only the time zone
is editable for now; name and slug stay with provisioning
(scripts/seed_dev_org.py)."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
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


class OrganizationResponse(BaseModel):
    id: str
    name: str
    time_zone: str
    can_edit_settings: bool


class OrganizationUpdateRequest(BaseModel):
    time_zone: str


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
    """Set the zone for local dates and hours in new Application records.
    Existing records keep the zone they were made in."""
    if context.role not in _SETTINGS_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an owner or administrator can change organization settings",
        )
    try:
        time_zone = validate_time_zone(payload.time_zone)
    except InvalidTimeZoneError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    organization = await _current(session, context)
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
    return _response(organization, context)
