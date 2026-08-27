"""Proves the RLS pattern documented in ARCHITECTURE.md §13 actually holds at
the database level: fail-closed when unset, and cross-organization access
impossible even with a known object ID (SECURITY.md §5, §24).
"""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.customers.models import Customer
from app.shared.db import set_tenant_context
from tests.integration.conftest import requires_database, scoped

pytestmark = requires_database


async def test_rls_fails_closed_when_org_context_unset(db_session: AsyncSession, two_organizations) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    db_session.add(Customer(organization_id=org_id, name="Acme Farms"))
    await db_session.flush()

    # Unset the org context entirely (simulating a bug that forgot to scope).
    await set_tenant_context(db_session, organization_id=None, user_id=None)

    result = await db_session.execute(select(Customer))
    assert result.scalars().all() == []  # zero rows, not all rows


async def test_organization_a_cannot_see_organization_bs_customers(
    db_session: AsyncSession, two_organizations
) -> None:
    org_a_id, org_b_id = two_organizations["org_a_id"], two_organizations["org_b_id"]

    await scoped(db_session, organization_id=org_a_id, user_id=two_organizations["user_a_id"])
    db_session.add(Customer(organization_id=org_a_id, name="Org A Customer"))
    await db_session.flush()

    await scoped(db_session, organization_id=org_b_id, user_id=two_organizations["user_b_id"])
    db_session.add(Customer(organization_id=org_b_id, name="Org B Customer"))
    await db_session.flush()

    result = await db_session.execute(select(Customer))
    names = {c.name for c in result.scalars().all()}
    assert names == {"Org B Customer"}


async def test_known_object_id_from_another_org_is_not_retrievable(
    db_session: AsyncSession, two_organizations
) -> None:
    org_a_id, org_b_id = two_organizations["org_a_id"], two_organizations["org_b_id"]

    await scoped(db_session, organization_id=org_a_id, user_id=two_organizations["user_a_id"])
    customer = Customer(organization_id=org_a_id, name="Secret Org A Customer")
    db_session.add(customer)
    await db_session.flush()
    known_id = customer.id

    # Switch to org B and try to fetch org A's row by its known primary key -
    # exactly the "manually change the object ID" attack from SECURITY.md §5.
    # populate_existing forces a real query instead of an identity-map hit,
    # so this actually exercises RLS rather than returning the object we
    # ourselves inserted earlier in this same session.
    await scoped(db_session, organization_id=org_b_id, user_id=two_organizations["user_b_id"])
    fetched = await db_session.get(Customer, known_id, populate_existing=True)
    assert fetched is None


async def test_cannot_insert_a_row_claiming_another_organization(
    db_session: AsyncSession, two_organizations
) -> None:
    org_a_id, org_b_id = two_organizations["org_a_id"], two_organizations["org_b_id"]

    await scoped(db_session, organization_id=org_a_id, user_id=two_organizations["user_a_id"])
    # WITH CHECK must reject a row whose organization_id doesn't match the
    # active session context, even though org_b_id is a real organization.
    db_session.add(Customer(organization_id=org_b_id, name="Forged org_id"))
    with pytest.raises(DBAPIError):
        await db_session.flush()
    await db_session.rollback()


async def test_nonexistent_organization_id_yields_zero_rows(db_session: AsyncSession) -> None:
    await set_tenant_context(db_session, organization_id=uuid.uuid4(), user_id=uuid.uuid4())
    result = await db_session.execute(select(Customer))
    assert result.scalars().all() == []
