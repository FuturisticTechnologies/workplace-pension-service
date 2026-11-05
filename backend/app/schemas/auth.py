"""Auth request/response schemas."""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    mfa_code: str | None = Field(default=None, min_length=6, max_length=10)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    tenant_id: UUID
    permissions: list[str]
    mfa_verified: bool = False


class CsrfTokenResponse(BaseModel):
    csrf_token: str


class MfaSetupResponse(BaseModel):
    method: str
    secret: str
    otpauth_uri: str


class MfaVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=10)


class MfaVerifyResponse(BaseModel):
    enabled: bool
    recovery_codes: list[str]


class OidcProviderCreate(BaseModel):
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
        if not parsed.netloc or (parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}):
            raise ValueError("OIDC issuer must use HTTPS, except for local development")
        return normalized

    @field_validator("client_secret_ref")
    @classmethod
    def _validate_secret_reference(cls, value: str | None) -> str | None:
        if value and not value.startswith("env:"):
            raise ValueError("OIDC client secrets must be referenced with env:NAME")
        return value


class OidcProviderRead(OidcProviderCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    created_at: datetime
    updated_at: datetime


class OidcAuthorizeResponse(BaseModel):
    authorization_url: str
    state: str
