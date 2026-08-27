from functools import lru_cache
from typing import Any

import jwt
from jwt import PyJWKClient

from app.config.settings import get_settings


class InvalidTokenError(Exception):
    """Raised when a bearer token fails signature, audience or expiry checks."""


@lru_cache
def _jwk_client() -> PyJWKClient:
    settings = get_settings()
    # PyJWKClient caches keys itself and refreshes on unknown kid, so a Supabase
    # key rotation does not require a backend restart.
    return PyJWKClient(settings.supabase_jwks_url, cache_keys=True, lifespan=3600)


def decode_supabase_jwt(token: str) -> dict[str, Any]:
    """Validate a Supabase Auth JWT and return its claims.

    The backend independently verifies the signature against Supabase's published
    JWKS on every request (ARCHITECTURE.md §19) - it never trusts a client-supplied
    claim without verification.
    """
    settings = get_settings()
    try:
        signing_key = _jwk_client().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256", "RS256"],
            audience=settings.supabase_jwt_aud,
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc

    if not claims.get("sub"):
        raise InvalidTokenError("token missing 'sub' claim")
    return claims
