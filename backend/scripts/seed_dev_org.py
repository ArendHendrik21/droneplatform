"""Bootstrap a development organization and grant an existing Supabase Auth
user membership in it.

There is deliberately no API endpoint for creating the *first* organization a
user belongs to: `organizations` has no INSERT grant for app_user (migration
0002) and organization_members' INSERT policy requires an already-active
`app.current_org_id` - so the very first membership must be created outside
the normal RLS-scoped request path (ARCHITECTURE.md §13, §19), the same way a
real deployment would provision a new tenant. This script runs with the
migrations/owner role for exactly that reason and must never be exposed as an
application endpoint.

Usage:
    uv run python scripts/seed_dev_org.py --user-id <supabase-user-uuid> --email you@example.com
"""

import argparse
import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.organizations.models import Organization
from app.users.models import OrganizationMember, OrganizationRole, User


async def seed(*, user_id: uuid.UUID, email: str, org_name: str, org_slug: str) -> None:
    settings = get_settings()
    engine = create_async_engine(settings.migrations_database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session, session.begin():
        org = (
            await session.execute(select(Organization).where(Organization.slug == org_slug))
        ).scalar_one_or_none()
        if org is None:
            org = Organization(name=org_name, slug=org_slug)
            session.add(org)
            await session.flush()
            print(f"Created organization {org.id} ({org_slug})")
        else:
            print(f"Using existing organization {org.id} ({org_slug})")

        await session.execute(
            pg_insert(User).values(id=user_id, email=email).on_conflict_do_update(
                index_elements=[User.id], set_={"email": email}
            )
        )

        existing_membership = (
            await session.execute(
                select(OrganizationMember).where(
                    OrganizationMember.organization_id == org.id, OrganizationMember.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if existing_membership is None:
            session.add(
                OrganizationMember(organization_id=org.id, user_id=user_id, role=OrganizationRole.OWNER)
            )
            print(f"Granted user {user_id} OWNER membership in {org.id}")
        else:
            print(f"User {user_id} is already a member of {org.id} ({existing_membership.role.value})")

    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", required=True, type=uuid.UUID, help="Supabase Auth user id (JWT 'sub')")
    parser.add_argument("--email", required=True)
    parser.add_argument("--org-name", default="Demo Organization")
    parser.add_argument("--org-slug", default="demo")
    args = parser.parse_args()
    asyncio.run(seed(user_id=args.user_id, email=args.email, org_name=args.org_name, org_slug=args.org_slug))


if __name__ == "__main__":
    main()
