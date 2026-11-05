"""Application settings.

Pydantic-settings reads from environment variables (and a `.env` file when
running natively). Validation is eager so misconfiguration fails fast on boot.
"""
from __future__ import annotations

import os
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

Environment = Literal["development", "staging", "production", "test"]


class PensionProviderConfig(BaseModel):
    """Non-secret configuration for one pension provider integration."""

    enabled: bool = True
    sandbox: bool = True
    base_url: str = ""
    client_id: str = ""
    credential_secret_ref: str | None = None
    timeout_seconds: float = Field(default=30.0, gt=0, le=120)


class OidcProviderConfig(BaseModel):
    """A file-managed OIDC provider that is synchronized into the tenant DB."""

    tenant_id: str | None = None
    code: str = Field(min_length=2, max_length=64)
    issuer: str = Field(min_length=8, max_length=500)
    client_id: str = Field(min_length=2, max_length=255)
    client_secret_ref: str | None = Field(default=None, max_length=255)
    scopes: str = "openid profile email"
    authorization_endpoint: str | None = None
    token_endpoint: str | None = None
    jwks_uri: str | None = None
    userinfo_endpoint: str | None = None
    enabled: bool = False
    auto_provision: bool = False
    required_for_privileged: bool = False

    @field_validator("issuer")
    @classmethod
    def _validate_issuer(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        parsed = urlparse(normalized)
        if not parsed.netloc or (
            parsed.scheme != "https"
            and parsed.hostname not in {"localhost", "127.0.0.1"}
        ):
            raise ValueError("OIDC issuer must use HTTPS, except for local development")
        return normalized

    @field_validator("client_secret_ref")
    @classmethod
    def _validate_secret_reference(cls, value: str | None) -> str | None:
        if value and not value.startswith(("env:", "file:")):
            raise ValueError("OIDC client secrets must use env:NAME or file:/path")
        return value


def resolve_secret(value: str) -> str:
    """Resolve a literal, environment-backed or file-backed secret value."""

    if value.startswith("env:"):
        return os.getenv(value[4:], "")
    if value.startswith("file:"):
        try:
            return Path(value[5:]).read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return value


def _default_pension_providers() -> dict[str, PensionProviderConfig]:
    return {
        "dry_run": PensionProviderConfig(),
        "nest": PensionProviderConfig(),
        "peoples_pension": PensionProviderConfig(),
    }


def _read_toml_settings(
    init_settings: PydanticBaseSettingsSource,
    dotenv_settings: PydanticBaseSettingsSource,
) -> dict[str, Any]:
    """Load the optional TOML file and flatten its named sections."""

    initial = init_settings()
    dotenv = dotenv_settings()
    configured_path = (
        initial.get("app_config_file")
        or initial.get("APP_CONFIG_FILE")
        or os.getenv("APP_CONFIG_FILE")
        or dotenv.get("app_config_file")
        or dotenv.get("APP_CONFIG_FILE")
    )
    if not configured_path:
        return {}

    path = Path(str(configured_path)).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.exists():
        raise ValueError(f"APP_CONFIG_FILE does not exist: {path}")
    if path.suffix.lower() != ".toml":
        raise ValueError("APP_CONFIG_FILE must point to a TOML file")

    with path.open("rb") as handle:
        document = tomllib.load(handle)

    values: dict[str, Any] = {}
    sections = {
        "app": "app",
        "local_admin": "local_admin",
        "database": "database",
        "redis": "redis",
        "jwt": "jwt",
        "hmrc": "hmrc",
        "auth": "auth",
        "security": "",
        "oidc": "oidc",
    }
    for section, prefix in sections.items():
        section_values = document.get(section, {})
        if not isinstance(section_values, dict):
            raise ValueError(f"TOML section [{section}] must be a table")
        for key, value in section_values.items():
            if key in {"providers"}:
                continue
            field_name = (
                key
                if not prefix or key.startswith(f"{prefix}_")
                else f"{prefix}_{key}"
            )
            values[field_name.upper()] = value

    pension = document.get("pension", {})
    if pension and not isinstance(pension, dict):
        raise ValueError("TOML section [pension] must be a table")
    pension_providers = pension.get("providers", {}) if pension else {}
    if pension_providers:
        if not isinstance(pension_providers, dict):
            raise ValueError("[pension.providers] must be a table")
        values["pension_providers"] = pension_providers

    oidc = document.get("oidc", {})
    oidc_providers = oidc.get("providers", []) if oidc else []
    if oidc_providers:
        if not isinstance(oidc_providers, list):
            raise ValueError("[oidc.providers] must be an array of tables")
        values["oidc_providers"] = oidc_providers
    return values


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------- Configuration file ----------
    app_config_file: str = Field(default="", alias="APP_CONFIG_FILE")

    # ---------- App ----------
    app_env: Environment = Field(default="development", alias="APP_ENV")
    app_debug: bool = Field(default=True, alias="APP_DEBUG")
    app_secret_key: str = Field(
        default="change-me-in-production-this-must-be-at-least-32-chars",
        alias="APP_SECRET_KEY",
    )
    app_cors_origins: str = Field(
        default="http://localhost:4200",
        alias="APP_CORS_ORIGINS",
    )
    local_admin_email: str = Field(
        default="admin@payrollfuturistic.co.uk",
        alias="LOCAL_ADMIN_EMAIL",
    )
    local_admin_password: str = Field(
        default="Admin12345!",
        alias="LOCAL_ADMIN_PASSWORD",
    )

    # ---------- Database ----------
    database_url: str = Field(
        default="postgresql+asyncpg://payroll:payroll_dev_pwd@localhost:5432/payroll",
        alias="DATABASE_URL",
    )
    database_url_sync: str = Field(
        default="postgresql+psycopg2://payroll:payroll_dev_pwd@localhost:5432/payroll",
        alias="DATABASE_URL_SYNC",
    )

    # ---------- Redis ----------
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")

    # ---------- JWT ----------
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_access_token_expire_minutes: int = Field(
        default=30, alias="JWT_ACCESS_TOKEN_EXPIRE_MINUTES"
    )
    jwt_refresh_token_expire_days: int = Field(
        default=7, alias="JWT_REFRESH_TOKEN_EXPIRE_DAYS"
    )

    # ---------- HMRC ----------
    hmrc_base_url: str = Field(
        default="https://test-api.service.hmrc.gov.uk",
        alias="HMRC_BASE_URL",
    )
    hmrc_client_id: str = Field(default="", alias="HMRC_CLIENT_ID")
    hmrc_client_secret: str = Field(default="", alias="HMRC_CLIENT_SECRET")
    hmrc_oauth_token_url: str = Field(
        default="https://test-api.service.hmrc.gov.uk/oauth/token",
        alias="HMRC_OAUTH_TOKEN_URL",
    )
    hmrc_transaction_engine_submission_url: str = Field(
        default="https://test-transaction-engine.tax.service.gov.uk/submission",
        alias="HMRC_TRANSACTION_ENGINE_SUBMISSION_URL",
    )
    hmrc_transaction_engine_poll_url: str = Field(
        default="https://test-transaction-engine.tax.service.gov.uk/poll",
        alias="HMRC_TRANSACTION_ENGINE_POLL_URL",
    )
    hmrc_live_transaction_engine_submission_url: str = Field(
        default="https://transaction-engine.tax.service.gov.uk/submission",
        alias="HMRC_LIVE_TRANSACTION_ENGINE_SUBMISSION_URL",
    )
    hmrc_live_transaction_engine_poll_url: str = Field(
        default="https://transaction-engine.tax.service.gov.uk/poll",
        alias="HMRC_LIVE_TRANSACTION_ENGINE_POLL_URL",
    )
    hmrc_live_submissions_enabled: bool = Field(
        default=False,
        alias="HMRC_LIVE_SUBMISSIONS_ENABLED",
    )
    rti_envelope_encryption_key: str = Field(
        default="",
        alias="RTI_ENVELOPE_ENCRYPTION_KEY",
    )
    auth_encryption_key: str = Field(default="", alias="AUTH_ENCRYPTION_KEY")
    oidc_allowed_issuers: str = Field(default="", alias="OIDC_ALLOWED_ISSUERS")
    mfa_enforcement_enabled: bool = Field(default=False, alias="MFA_ENFORCEMENT_ENABLED")
    oidc_enabled: bool = Field(default=False, alias="OIDC_ENABLED")
    oidc_redirect_uri: str = Field(default="http://localhost:8000/api/v1/auth/oidc/callback", alias="OIDC_REDIRECT_URI")
    pension_providers: dict[str, PensionProviderConfig] = Field(
        default_factory=_default_pension_providers
    )
    oidc_providers: list[OidcProviderConfig] = Field(default_factory=list)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        def toml_settings() -> dict[str, Any]:
            return _read_toml_settings(init_settings, dotenv_settings)

        # Explicit constructor values, process environment and .env values
        # override TOML. This keeps secrets injectable by the deployment system.
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            toml_settings,
            file_secret_settings,
        )  # type: ignore[return-value]

    # ---------- Derived ----------
    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.app_cors_origins.split(",") if o.strip()]

    @property
    def app_secret_key_value(self) -> str:
        return resolve_secret(self.app_secret_key)

    @property
    def local_admin_password_value(self) -> str:
        return resolve_secret(self.local_admin_password)

    @property
    def rti_envelope_encryption_key_value(self) -> str:
        return resolve_secret(self.rti_envelope_encryption_key)

    @property
    def auth_encryption_key_value(self) -> str:
        return resolve_secret(self.auth_encryption_key)

    @property
    def hmrc_client_id_value(self) -> str:
        return resolve_secret(self.hmrc_client_id)

    @property
    def hmrc_client_secret_value(self) -> str:
        return resolve_secret(self.hmrc_client_secret)

    @field_validator("app_secret_key")
    @classmethod
    def _secret_not_default_in_prod(cls, v: str, info) -> str:  # type: ignore[no-untyped-def]
        env = (info.data or {}).get("app_env")
        if env == "production" and v.startswith("change-me"):
            raise ValueError("APP_SECRET_KEY must be overridden in production")
        return v

    @model_validator(mode="after")
    def _rti_envelope_key_required_in_prod(self) -> Settings:
        if self.app_env == "production":
            key = self.rti_envelope_encryption_key_value.strip()
            if len(key) < 32:
                raise ValueError(
                    "RTI_ENVELOPE_ENCRYPTION_KEY must be set to at least "
                    "32 characters in production"
                )
            if len(self.auth_encryption_key_value.strip()) < 32:
                raise ValueError(
                    "AUTH_ENCRYPTION_KEY must be set to at least 32 characters in production"
                )

            if self.app_debug:
                raise ValueError("APP_DEBUG must be false in production")
            if self.local_admin_password_value == "Admin12345!":
                raise ValueError("LOCAL_ADMIN_PASSWORD must be overridden in production")
            if len(self.app_secret_key_value) < 32:
                raise ValueError("APP_SECRET_KEY must resolve to at least 32 characters in production")
            if self.database_url.lower().startswith("sqlite"):
                raise ValueError("DATABASE_URL must use PostgreSQL in production")
            if "*" in self.cors_origins_list:
                raise ValueError("APP_CORS_ORIGINS cannot allow every origin in production")

            if self.hmrc_live_submissions_enabled:
                missing = [
                    name
                    for name, value in (
                        ("HMRC_CLIENT_ID", self.hmrc_client_id_value),
                        ("HMRC_CLIENT_SECRET", self.hmrc_client_secret_value),
                        (
                            "HMRC_LIVE_TRANSACTION_ENGINE_SUBMISSION_URL",
                            self.hmrc_live_transaction_engine_submission_url,
                        ),
                        (
                            "HMRC_LIVE_TRANSACTION_ENGINE_POLL_URL",
                            self.hmrc_live_transaction_engine_poll_url,
                        ),
                    )
                    if not value.strip()
                ]
                if missing:
                    raise ValueError(
                        "Live HMRC submissions require: " + ", ".join(missing)
                    )
                live_urls = (
                    self.hmrc_live_transaction_engine_submission_url,
                    self.hmrc_live_transaction_engine_poll_url,
                )
                if any("test-" in url or "sandbox" in url for url in live_urls):
                    raise ValueError(
                        "Live HMRC submission URLs must not point to test or sandbox hosts"
                    )
        return self


@lru_cache
def get_settings() -> Settings:
    """Cached singleton accessor."""
    return Settings()
