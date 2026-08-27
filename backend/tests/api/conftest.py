"""API-level tests exercise the real FastAPI app over HTTP (ASGI in-process,
no live server process) with real Supabase-shaped JWTs, verified the same way
the app verifies a real Supabase token: fetch a JWKS document, check the
signature. There is no live Supabase project in local/CI environments, so
this fixture set stands up a local HTTP server serving a JWKS document for a
throwaway ES256 keypair, and points the app's JWT verification at it for the
duration of each test - this is not mocking application logic, only
substituting the external key-serving endpoint (TESTING.md §10).
"""

import json
import threading
import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import jwt as pyjwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.auth.jwt as auth_jwt_module
from app.config.settings import get_settings
from app.organizations.models import Organization
from app.users.models import OrganizationMember, OrganizationRole, User
from tests.integration.conftest import requires_database

pytestmark = requires_database

_PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
_KID = "test-key-1"
_JWK = ECAlgorithm(ECAlgorithm.SHA256).to_jwk(_PRIVATE_KEY.public_key(), as_dict=True)
_JWK.update({"kid": _KID, "use": "sig", "alg": "ES256"})
_JWKS_DOCUMENT = json.dumps({"keys": [_JWK]}).encode()


class _JWKSHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(_JWKS_DOCUMENT)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass  # keep test output clean - no per-request access log


@pytest.fixture(scope="session")
def jwks_server_url() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), _JWKSHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/jwks.json"
    finally:
        server.shutdown()
        thread.join()


@pytest.fixture
def mock_supabase_auth(monkeypatch: pytest.MonkeyPatch, jwks_server_url: str) -> Iterator[None]:
    """Redirects the app's JWT verification at the local JWKS server above for
    the duration of one test, then restores it - so decode_supabase_jwt's
    lru_cache never carries a stale PyJWKClient into an unrelated test.
    """
    patched = get_settings().model_copy(
        update={"supabase_jwks_url": jwks_server_url, "supabase_jwt_aud": "authenticated"}
    )
    monkeypatch.setattr(auth_jwt_module, "get_settings", lambda: patched)
    auth_jwt_module._jwk_client.cache_clear()
    yield
    auth_jwt_module._jwk_client.cache_clear()


@pytest.fixture
def mint_token() -> Callable[..., str]:
    def _mint(
        *,
        user_id: uuid.UUID,
        email: str | None = None,
        expires_in: int = 3600,
        aud: str = "authenticated",
    ) -> str:
        # users.email is UNIQUE, so a fixed default across many test users
        # sharing one database would collide - derive one from user_id instead.
        email = email or f"{user_id.hex[:8]}@example.com"
        now = int(time.time())
        return pyjwt.encode(
            {"sub": str(user_id), "email": email, "aud": aud, "iat": now, "exp": now + expires_in},
            _PRIVATE_KEY,
            algorithm="ES256",
            headers={"kid": _KID},
        )

    return _mint


@pytest_asyncio.fixture(autouse=True)
async def _dispose_shared_engine_after_test() -> AsyncIterator[None]:
    """Code under test that doesn't go through the FastAPI dependency above -
    tenant_session(), used directly by app.processing.tasks - still reads the
    same module-level singleton engine from app.shared.db, so its pooled
    connections can also be left bound to a now-closed per-test event loop.
    Disposing it after every test forces the next test's first use to open
    fresh connections under its own loop (SQLAlchemy's documented guidance
    for an AsyncEngine that outlives a single event loop).
    """
    yield
    from app.shared.db import engine as shared_engine

    await shared_engine.dispose()


@pytest_asyncio.fixture
async def api_client(mock_supabase_auth: None) -> AsyncIterator[httpx.AsyncClient]:
    """A fresh engine per test, overriding the app's module-level singleton
    engine (app.shared.db.engine) for the duration of this test. That engine
    is created once at process import time and bound to whatever event loop
    was current then; pytest-asyncio gives each test its own event loop by
    default, so reusing the singleton across tests breaks asyncpg's
    connections the same way tests/integration's per-test `db_session`
    fixture already avoids by never sharing an engine across tests.
    """
    from app.main import app  # imported lazily so mock_supabase_auth patches first
    from app.shared.db import get_db_session

    engine = create_async_engine(get_settings().database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def _override_get_db_session() -> AsyncIterator:
        async with session_factory() as session, session.begin():
            yield session

    app.dependency_overrides[get_db_session] = _override_get_db_session
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        del app.dependency_overrides[get_db_session]
        await engine.dispose()


@pytest_asyncio.fixture
async def make_org_member() -> AsyncIterator[Callable[..., object]]:
    """Bootstraps an organization + user + membership directly via the
    migrations/owner role, mirroring scripts/seed_dev_org.py - the same way a
    real deployment's very first tenant is provisioned outside the normal
    RLS-scoped request path (ARCHITECTURE.md §19).
    """
    settings = get_settings()
    owner_engine = create_async_engine(settings.migrations_database_url)
    owner_factory = async_sessionmaker(owner_engine, expire_on_commit=False)

    async def _make(role: OrganizationRole = OrganizationRole.OWNER) -> dict[str, uuid.UUID]:
        org_id, user_id = uuid.uuid4(), uuid.uuid4()
        async with owner_factory() as session, session.begin():
            session.add(Organization(id=org_id, name="Test Org", slug=f"org-{org_id.hex[:8]}"))
            session.add(User(id=user_id, email=f"{user_id.hex[:8]}@example.com"))
            await session.flush()
            session.add(OrganizationMember(organization_id=org_id, user_id=user_id, role=role))
        return {"org_id": org_id, "user_id": user_id}

    yield _make
    await owner_engine.dispose()
