"""Production configuration safety checks."""
from __future__ import annotations

import pytest
from app.core.config import Settings
from pydantic import ValidationError


def _production_settings(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "APP_ENV": "production",
        "APP_DEBUG": "false",
        "APP_SECRET_KEY": "production-secret-key-with-more-than-32-characters",
        "LOCAL_ADMIN_PASSWORD": "another-production-password",
        "DATABASE_URL": "postgresql+asyncpg://user:password@db/payroll",
        "RTI_ENVELOPE_ENCRYPTION_KEY": "production-rti-key-with-more-than-32-characters",
        "AUTH_ENCRYPTION_KEY": "production-auth-key-with-more-than-32-characters",
        "APP_CORS_ORIGINS": "https://payroll.example.com",
    }
    values.update(overrides)
    return values


def test_production_settings_accept_secure_values() -> None:
    settings = Settings(**_production_settings())

    assert settings.app_env == "production"
    assert settings.app_debug is False


@pytest.mark.parametrize(
    "override, message",
    [
        ({"APP_DEBUG": "true"}, "APP_DEBUG"),
        ({"LOCAL_ADMIN_PASSWORD": "Admin12345!"}, "LOCAL_ADMIN_PASSWORD"),
        ({"DATABASE_URL": "sqlite+aiosqlite:///payroll.db"}, "DATABASE_URL"),
        ({"APP_CORS_ORIGINS": "*"}, "APP_CORS_ORIGINS"),
    ],
)
def test_production_settings_reject_unsafe_values(
    override: dict[str, object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(**_production_settings(**override))


def test_live_hmrc_requires_credentials_and_non_test_urls() -> None:
    with pytest.raises(ValidationError, match="HMRC_CLIENT_ID"):
        Settings(**_production_settings(HMRC_LIVE_SUBMISSIONS_ENABLED="true"))

    with pytest.raises(ValidationError, match="test or sandbox"):
        Settings(
            **_production_settings(
                HMRC_LIVE_SUBMISSIONS_ENABLED="true",
                HMRC_CLIENT_ID="client-id",
                HMRC_CLIENT_SECRET="client-secret",
                HMRC_LIVE_TRANSACTION_ENGINE_SUBMISSION_URL="https://test-transaction-engine.tax.service.gov.uk/submission",
                HMRC_LIVE_TRANSACTION_ENGINE_POLL_URL="https://transaction-engine.tax.service.gov.uk/poll",
            )
        )


def test_toml_configuration_loads_provider_catalog_and_oidc_settings(tmp_path) -> None:  # type: ignore[no-untyped-def]
    config_path = tmp_path / "settings.toml"
    config_path.write_text(
        """
[app]
env = "test"
debug = false
secret_key = "test-config-secret-key-with-more-than-32-characters"

[hmrc]
base_url = "https://hmrc.example.test"

[security]
auth_encryption_key = "config-auth-key"
rti_envelope_encryption_key = "config-rti-key"

[pension.providers.nest]
enabled = true
sandbox = false
base_url = "https://nest.example.test"
credential_secret_ref = "env:NEST_CLIENT_SECRET"

[[oidc.providers]]
code = "corporate"
issuer = "https://login.example.test"
client_id = "payroll-client"
client_secret_ref = "env:OIDC_CLIENT_SECRET"
enabled = true
""",
        encoding="utf-8",
    )

    settings = Settings(APP_CONFIG_FILE=str(config_path))

    assert settings.app_env == "test"
    assert settings.app_debug is False
    assert settings.hmrc_base_url == "https://hmrc.example.test"
    assert settings.pension_providers["nest"].sandbox is False
    assert settings.pension_providers["nest"].credential_secret_ref == "env:NEST_CLIENT_SECRET"
    assert settings.oidc_providers[0].code == "corporate"
