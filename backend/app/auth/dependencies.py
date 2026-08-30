import uuid

import structlog
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.context import RequestContext
from app.auth.jwt import InvalidTokenError, decode_supabase_jwt
from app.shared.db import get_db_session, set_tenant_context
from app.users.models import OrganizationMember, OrganizationRole, User

logger = structlog.get_logger(__name__)


async def get_bearer_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return authorization.split(" ", 1)[1].strip()


async def get_request_context(
    token: str = Depends(get_bearer_token),
    session: AsyncSession = Depends(get_db_session),
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
) -> RequestContext:
    """Resolve identity and organization membership server-side, and arm RLS
    for the remainder of the request's transaction (ARCHITECTURE.md §19, §13).
    """
    try:
        claims = decode_supabase_jwt(token)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = uuid.UUID(claims["sub"])
    email = claims.get("email", "")

    # Arm the current_user_id GUC only, so the self-scoped users/membership
    # RLS policies allow this lookup before an organization is chosen.
    await set_tenant_context(session, organization_id=None, user_id=user_id)

    await session.execute(
        pg_insert(User)
        .values(id=user_id, email=email)
        .on_conflict_do_update(index_elements=[User.id], set_={"email": email})
    )

    memberships = (
        (
            await session.execute(
                select(OrganizationMember).where(OrganizationMember.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )

    if not memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not a member of any organization",
        )

    if x_organization_id:
        try:
            requested_org_id = uuid.UUID(x_organization_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid X-Organization-Id"
            ) from exc
        membership = next((m for m in memberships if m.organization_id == requested_org_id), None)
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User is not a member of the requested organization",
            )
    elif len(memberships) == 1:
        membership = memberships[0]
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ambiguous organization: user belongs to multiple organizations, "
            "specify X-Organization-Id",
        )

    await set_tenant_context(session, organization_id=membership.organization_id, user_id=user_id)

    logger.info(
        "request_context_resolved",
        user_id=str(user_id),
        organization_id=str(membership.organization_id),
        role=membership.role.value,
    )

    return RequestContext(
        user_id=user_id,
        email=email,
        organization_id=membership.organization_id,
        role=membership.role,
    )


# Every role except read_only_customer (SECURITY.md §4, §6). There is no
# customer-portal-scoped view of any current endpoint yet (PROJECT_SPEC.md
# §20: "customer portal permissions must be strictly separated" - a future,
# not-yet-built, deliberately narrow view), so a read_only_customer member
# gets no access to internal Customer/Property/Job management rather than a
# guessed partial view (deny-by-default, SECURITY.md §2).
_STAFF_ROLES = frozenset(OrganizationRole) - {OrganizationRole.READ_ONLY_CUSTOMER}


def require_staff_role(context: RequestContext = Depends(get_request_context)) -> RequestContext:
    """FastAPI dependency: 403s any role with no defined product surface yet.

    Explicit and centralized (SECURITY.md §6: "Permissions should be explicit
    rather than relying on arbitrary role-name checks throughout the
    codebase") rather than an ad hoc `if context.role == ...` in each handler.
    """
    if context.role not in _STAFF_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account does not have access to this resource",
        )
    return context
