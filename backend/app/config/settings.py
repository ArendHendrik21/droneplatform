from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-based configuration. See backend/.env.example for all keys.

    Never hard-code secrets or environment-specific values here (ARCHITECTURE.md §26).
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = Field(default="development")
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")

    # Runtime connection, used by the API and Celery workers: the least-privilege
    # app_user role, never the migration-owner role (ARCHITECTURE.md §13).
    database_url: str
    database_pool_size: int = Field(default=10)
    database_max_overflow: int = Field(default=5)

    # Alembic-only connection: the elevated owner role that can CREATE ROLE /
    # GRANT / ALTER TABLE. Never used by request-handling or worker code.
    migrations_database_url: str

    redis_url: str
    celery_broker_url: str
    celery_result_backend: str

    supabase_url: str
    supabase_jwt_aud: str = Field(default="authenticated")
    supabase_jwks_url: str

    storage_endpoint_url: str
    storage_access_key_id: str
    storage_secret_access_key: str
    storage_bucket: str
    storage_region: str = Field(default="us-east-1")
    storage_use_path_style: bool = Field(default=True)

    cors_allowed_origins: str = Field(default="http://localhost:3000")

    # Base URL of the web app, used to build the share link of a report
    # delivery (/r/<token>, docs/adr/0008-report-delivery.md).
    public_app_url: str = Field(default="http://localhost:3000")

    max_upload_size_bytes: int = Field(default=200 * 1024 * 1024)  # 200 MB

    # BRP Gewaspercelen (RVO via PDOK, public domain) - property boundary
    # lookup by point (app/properties/brp.py).
    brp_parcels_url: str = Field(
        default="https://api.pdok.nl/rvo/gewaspercelen/ogc/v1/collections/brpgewas/items"
    )

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def _forbid_unsafe_production_config(self) -> "Settings":
        # SECURITY.md §19: production must never run with debug settings or permissive CORS.
        if self.is_production:
            if self.debug:
                raise ValueError("DEBUG must be false when APP_ENV=production")
            if "*" in self.cors_origins_list:
                raise ValueError("CORS_ALLOWED_ORIGINS must not be '*' when APP_ENV=production")
            if not self.public_app_url.startswith("https://"):
                raise ValueError("PUBLIC_APP_URL must use https when APP_ENV=production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
