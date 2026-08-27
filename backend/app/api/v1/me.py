from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.context import RequestContext
from app.auth.dependencies import get_request_context
from app.organizations.models import Organization
from app.shared.db import get_db_session
from app.users.models import OrganizationRole

router = APIRouter(tags=["me"])


class MeResponse(BaseModel):
    user_id: str
    email: str
    organization_id: str
    organization_name: str
    role: OrganizationRole


@router.get("/me", response_model=MeResponse)
async def get_me(
    context: RequestContext = Depends(get_request_context),
    session: AsyncSession = Depends(get_db_session),
) -> MeResponse:
    organization = await session.get(Organization, context.organization_id)
    return MeResponse(
        user_id=str(context.user_id),
        email=context.email,
        organization_id=str(context.organization_id),
        organization_name=organization.name if organization else "",
        role=context.role,
    )
