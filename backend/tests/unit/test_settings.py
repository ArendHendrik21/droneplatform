import pytest

from app.config.settings import Settings


def _base_kwargs(**overrides) -> dict:
    defaults = dict(
        database_url="postgresql+asyncpg://app_user:x@localhost/db",
        migrations_database_url="postgresql+asyncpg://owner:x@localhost/db",
        redis_url="redis://localhost:6379/0",
        celery_broker_url="redis://localhost:6379/0",
        celery_result_backend="redis://localhost:6379/1",
        supabase_url="https://x.supabase.co",
        supabase_jwks_url="https://x.supabase.co/auth/v1/.well-known/jwks.json",
        storage_endpoint_url="http://localhost:9000",
        storage_access_key_id="x",
        storage_secret_access_key="x",
        storage_bucket="bucket",
    )
    defaults.update(overrides)
    return defaults


def test_production_forbids_debug_mode() -> None:
    with pytest.raises(ValueError, match="DEBUG must be false"):
        Settings(**_base_kwargs(app_env="production", debug=True))


def test_production_forbids_wildcard_cors() -> None:
    with pytest.raises(ValueError, match="CORS_ALLOWED_ORIGINS must not be"):
        Settings(**_base_kwargs(app_env="production", cors_allowed_origins="*"))


def test_production_allows_safe_configuration() -> None:
    settings = Settings(
        **_base_kwargs(
            app_env="production",
            debug=False,
            cors_allowed_origins="https://app.example.com",
            public_app_url="https://app.example.com",
        )
    )
    assert settings.is_production is True
    assert settings.cors_origins_list == ["https://app.example.com"]


def test_production_requires_https_share_links() -> None:
    with pytest.raises(ValueError, match="PUBLIC_APP_URL must use https"):
        Settings(
            **_base_kwargs(
                app_env="production",
                cors_allowed_origins="https://app.example.com",
                public_app_url="http://app.example.com",
            )
        )


def test_development_allows_debug_mode() -> None:
    settings = Settings(**_base_kwargs(app_env="development", debug=True))
    assert settings.is_production is False
