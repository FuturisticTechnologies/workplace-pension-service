"""Authentication endpoints."""
from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from secrets import compare_digest, token_urlsafe
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_mfa import (
    decrypt_auth_secret,
    encrypt_auth_secret,
    hash_recovery_code,
    new_totp_secret,
    recovery_code,
    totp_uri,
    verify_totp,
)
from app.core.config import get_settings, resolve_secret
from app.core.database import get_db, set_tenant_context
from app.core.payroll_framework import DEFAULT_TENANT_ID, SYSTEM_PERMISSIONS
from app.core.rbac import AccessContext, _permission_codes_for_user, require_permission
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    verify_password,
)
from app.models.audit_log import AuditLog
from app.models.identity import (
    ExternalIdentity,
    MfaCredential,
    MfaRecoveryCode,
    OidcLoginState,
    OidcProvider,
)
from app.models.rbac import Role, UserTenantRole
from app.models.user import User
from app.schemas.auth import (
    CsrfTokenResponse,
    LoginRequest,
    MfaSetupResponse,
    MfaVerifyRequest,
    MfaVerifyResponse,
    OidcAuthorizeResponse,
    OidcProviderCreate,
    OidcProviderRead,
    TokenResponse,
)

router = APIRouter()
settings = get_settings()
_SYSTEM_PERMISSION_CODES = sorted(permission["code"] for permission in SYSTEM_PERMISSIONS)


def _issuer_allowed(issuer: str) -> bool:
    configured = [item.strip().rstrip("/") for item in settings.oidc_allowed_issuers.split(",") if item.strip()]
    return not configured or issuer.rstrip("/") in configured


@router.get("/csrf", response_model=CsrfTokenResponse)
async def csrf_token(response: Response) -> CsrfTokenResponse:
    token = token_urlsafe(32)
    response.set_cookie(
        "csrf_token",
        token,
        secure=settings.app_env == "production",
        httponly=False,
        samesite="strict",
        path="/",
    )
    return CsrfTokenResponse(csrf_token=token)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    stmt = select(User).where(User.email == payload.email)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is disabled",
        )

    mfa_verified = False
    if user.mfa_enabled:
        credential_result = await db.execute(
            select(MfaCredential).where(
                MfaCredential.user_id == user.id,
                MfaCredential.method == "totp",
                MfaCredential.enabled.is_(True),
            )
        )
        credential = credential_result.scalar_one_or_none()
        recovery = None
        totp_valid = credential is not None and payload.mfa_code is not None and verify_totp(
            decrypt_auth_secret(credential.secret_ciphertext), payload.mfa_code
        )
        if not totp_valid and credential is not None and payload.mfa_code:
            recovery_result = await db.execute(
                select(MfaRecoveryCode).where(
                    MfaRecoveryCode.credential_id == credential.id,
                    MfaRecoveryCode.code_hash == hash_recovery_code(payload.mfa_code),
                    MfaRecoveryCode.used_at.is_(None),
                )
                .with_for_update()
            )
            recovery = recovery_result.scalar_one_or_none()
        if credential is None or payload.mfa_code is None or (not totp_valid and recovery is None):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="MFA code required or invalid")
        credential.last_used_at = datetime.now(UTC)
        if recovery is not None:
            recovery.used_at = datetime.now(UTC)
        mfa_verified = True
        await db.commit()

    tenant_id = DEFAULT_TENANT_ID
    await set_tenant_context(db, tenant_id, is_superuser=user.is_superuser)
    if user.is_superuser:
        permissions = _SYSTEM_PERMISSION_CODES
    else:
        permissions = sorted(await _permission_codes_for_user(db, user.id, tenant_id))

    claims = {
        "role": user.role,
        "tenant_id": str(tenant_id),
        "permissions": permissions,
        "mfa_verified": mfa_verified,
        "mfa_setup_required": settings.mfa_enforcement_enabled and not user.mfa_enabled,
    }
    return TokenResponse(
        access_token=create_access_token(str(user.id), claims),
        refresh_token=create_refresh_token(str(user.id)),
        token_type="bearer",
        tenant_id=tenant_id,
        permissions=permissions,
        mfa_verified=mfa_verified,
    )


@router.post("/mfa/setup", response_model=MfaSetupResponse)
async def mfa_setup(
    access: AccessContext = Depends(require_permission("auth:mfa:manage")),
) -> MfaSetupResponse:
    secret = new_totp_secret()
    result = await access.db.execute(
        select(MfaCredential).where(MfaCredential.user_id == access.user.id, MfaCredential.method == "totp")
    )
    credential = result.scalar_one_or_none()
    if credential is None:
        credential = MfaCredential(user_id=access.user.id, method="totp", secret_ciphertext=encrypt_auth_secret(secret), enabled=False)
        access.db.add(credential)
    else:
        credential.secret_ciphertext = encrypt_auth_secret(secret)
        credential.enabled = False
        credential.verified_at = None
    access.db.add(AuditLog(actor_user_id=access.user.id, event_type="auth.mfa_setup_started", entity_type="user", entity_id=str(access.user.id), payload={"method": "totp"}))
    await access.db.commit()
    return MfaSetupResponse(method="totp", secret=secret, otpauth_uri=totp_uri(secret, access.user.email))


@router.post("/mfa/verify", response_model=MfaVerifyResponse)
async def mfa_verify(
    payload: MfaVerifyRequest,
    access: AccessContext = Depends(require_permission("auth:mfa:manage")),
) -> MfaVerifyResponse:
    result = await access.db.execute(
        select(MfaCredential).where(MfaCredential.user_id == access.user.id, MfaCredential.method == "totp")
    )
    credential = result.scalar_one_or_none()
    if credential is None or not verify_totp(decrypt_auth_secret(credential.secret_ciphertext), payload.code):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid MFA code")
    credential.enabled = True
    credential.verified_at = datetime.now(UTC)
    access.user.mfa_enabled = True
    await access.db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.credential_id == credential.id))
    codes = [recovery_code() for _ in range(8)]
    for code in codes:
        access.db.add(MfaRecoveryCode(credential_id=credential.id, code_hash=hash_recovery_code(code)))
    access.db.add(AuditLog(actor_user_id=access.user.id, event_type="auth.mfa_enabled", entity_type="user", entity_id=str(access.user.id), payload={"method": "totp"}))
    await access.db.commit()
    return MfaVerifyResponse(enabled=True, recovery_codes=codes)


@router.get("/mfa/status")
async def mfa_status(
    access: AccessContext = Depends(require_permission("auth:mfa:manage")),
) -> dict[str, object]:
    return {"enabled": access.user.mfa_enabled, "mfa_verified": access.mfa_verified, "method": "totp" if access.user.mfa_enabled else None}


@router.get("/oidc/providers", response_model=list[OidcProviderRead])
async def list_oidc_providers(
    access: AccessContext = Depends(require_permission("auth:sso:manage")),
) -> list[OidcProviderRead]:
    await set_tenant_context(access.db, access.tenant_id, is_superuser=access.user.is_superuser)
    result = await access.db.execute(select(OidcProvider).where(OidcProvider.tenant_id == access.tenant_id).order_by(OidcProvider.created_at))
    return [OidcProviderRead.model_validate(provider) for provider in result.scalars().all()]


@router.post("/oidc/providers", response_model=OidcProviderRead, status_code=status.HTTP_201_CREATED)
async def create_oidc_provider(
    payload: OidcProviderCreate,
    access: AccessContext = Depends(require_permission("auth:sso:manage")),
) -> OidcProviderRead:
    await set_tenant_context(access.db, access.tenant_id, is_superuser=access.user.is_superuser)
    if not _issuer_allowed(payload.issuer):
        raise HTTPException(status_code=400, detail="OIDC issuer is not allowlisted")
    provider = OidcProvider(**payload.model_dump(), tenant_id=access.tenant_id)
    access.db.add(provider)
    try:
        await access.db.flush()
        access.db.add(AuditLog(actor_user_id=access.user.id, event_type="auth.oidc_provider_created", entity_type="oidc_provider", entity_id=str(provider.id), payload={"code": provider.code, "issuer": provider.issuer}))
        await access.db.commit()
        await access.db.refresh(provider)
    except Exception as exc:
        await access.db.rollback()
        raise HTTPException(status_code=409, detail="OIDC provider already exists or is invalid") from exc
    return OidcProviderRead.model_validate(provider)


@router.get("/oidc/{provider_code}/authorize", response_model=OidcAuthorizeResponse)
async def oidc_authorize(
    provider_code: str,
    tenant_id: str,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> OidcAuthorizeResponse:
    from uuid import UUID

    try:
        requested_tenant = UUID(tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid tenant id") from exc
    await set_tenant_context(db, requested_tenant, is_superuser=True)
    result = await db.execute(select(OidcProvider).where(OidcProvider.tenant_id == requested_tenant, OidcProvider.code == provider_code, OidcProvider.enabled.is_(True)))
    provider = result.scalar_one_or_none()
    if provider is None or not settings.oidc_enabled or not _issuer_allowed(provider.issuer):
        raise HTTPException(status_code=404, detail="OIDC provider is not available")
    nonce = token_urlsafe(32)
    code_verifier = token_urlsafe(48)
    code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip("=")
    state = token_urlsafe(48)
    authorization_endpoint = provider.authorization_endpoint
    if not authorization_endpoint:
        async with httpx.AsyncClient(timeout=10) as client:
            discovery = await client.get(provider.issuer.rstrip("/") + "/.well-known/openid-configuration")
            discovery.raise_for_status()
            metadata = discovery.json()
        authorization_endpoint = metadata["authorization_endpoint"]
        provider.authorization_endpoint = authorization_endpoint
        provider.token_endpoint = provider.token_endpoint or metadata.get("token_endpoint")
        provider.jwks_uri = provider.jwks_uri or metadata.get("jwks_uri")
    db.add(
        OidcLoginState(
            tenant_id=requested_tenant,
            provider_id=provider.id,
            state_hash=hashlib.sha256(state.encode()).hexdigest(),
            nonce=nonce,
            code_verifier_ciphertext=encrypt_auth_secret(code_verifier),
            redirect_uri=settings.oidc_redirect_uri,
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
    )
    await db.commit()
    response.set_cookie(
        "oidc_state",
        state,
        max_age=600,
        secure=settings.app_env == "production",
        httponly=True,
        samesite="lax",
        path="/api/v1/auth/oidc",
    )
    query = urlencode({"client_id": provider.client_id, "response_type": "code", "scope": provider.scopes, "redirect_uri": settings.oidc_redirect_uri, "state": state, "nonce": nonce, "code_challenge": code_challenge, "code_challenge_method": "S256"})
    return OidcAuthorizeResponse(authorization_url=f"{authorization_endpoint}?{query}", state=state)


@router.get("/oidc/callback", response_model=TokenResponse)
async def oidc_callback(
    code: str,
    state: str,
    response: Response,
    oidc_state_cookie: str | None = Cookie(default=None, alias="oidc_state"),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    from uuid import UUID

    if oidc_state_cookie is None or not compare_digest(oidc_state_cookie, state):
        raise HTTPException(status_code=400, detail="OIDC browser session state mismatch")
    now = datetime.now(UTC)
    await set_tenant_context(db, DEFAULT_TENANT_ID, is_superuser=True)
    state_result = await db.execute(
        select(OidcLoginState)
        .where(
            OidcLoginState.state_hash == hashlib.sha256(state.encode()).hexdigest(),
            OidcLoginState.consumed_at.is_(None),
            OidcLoginState.expires_at > now,
        )
        .with_for_update()
    )
    login_state = state_result.scalar_one_or_none()
    if login_state is None:
        raise HTTPException(status_code=400, detail="Invalid, expired or already used OIDC state")
    provider_id = UUID(str(login_state.provider_id))
    tenant_id = UUID(str(login_state.tenant_id))
    await set_tenant_context(db, tenant_id, is_superuser=True)
    provider = await db.get(OidcProvider, provider_id)
    if provider is None or provider.tenant_id != tenant_id:
        raise HTTPException(status_code=400, detail="OIDC provider not found")
    if not provider.token_endpoint or not provider.jwks_uri:
        raise HTTPException(status_code=409, detail="OIDC provider discovery metadata is incomplete")
    token_data = {"grant_type": "authorization_code", "code": code, "redirect_uri": login_state.redirect_uri, "client_id": provider.client_id, "code_verifier": decrypt_auth_secret(login_state.code_verifier_ciphertext)}
    secret_ref = provider.client_secret_ref or ""
    if secret_ref:
        token_data["client_secret"] = resolve_secret(secret_ref)
    async with httpx.AsyncClient(timeout=10) as client:
        token_response = await client.post(provider.token_endpoint, data=token_data)
        token_response.raise_for_status()
        token_body = token_response.json()
        id_token = token_body.get("id_token")
        if not id_token:
            raise HTTPException(status_code=401, detail="OIDC provider did not return an ID token")
        keys_response = await client.get(provider.jwks_uri)
        keys_response.raise_for_status()
        keys = keys_response.json().get("keys", [])
    header = jwt.get_unverified_header(id_token)
    jwk = next((item for item in keys if item.get("kid") == header.get("kid")), None)
    if jwk is None:
        raise HTTPException(status_code=401, detail="OIDC signing key not found")
    verified = jwt.decode(id_token, key=jwt.PyJWK(jwk).key, algorithms=[header["alg"]], audience=provider.client_id, issuer=provider.issuer)
    if verified.get("nonce") != login_state.nonce:
        raise HTTPException(status_code=401, detail="OIDC nonce validation failed")
    subject = str(verified.get("sub", ""))
    email = str(verified.get("email", "")).lower()
    if not subject or not email:
        raise HTTPException(status_code=401, detail="OIDC identity is missing subject or email")
    login_state.consumed_at = now
    await db.commit()
    await set_tenant_context(db, tenant_id, is_superuser=True)
    identity_result = await db.execute(select(ExternalIdentity).where(ExternalIdentity.provider_id == provider.id, ExternalIdentity.subject == subject))
    identity = identity_result.scalar_one_or_none()
    user = await db.get(User, identity.user_id) if identity else None
    if user is None:
        user_result = await db.execute(select(User).where(User.email == email))
        user = user_result.scalar_one_or_none()
    if user is None and not provider.auto_provision:
        raise HTTPException(status_code=403, detail="OIDC identity is not linked to an application user")
    if user is not None and not user.is_active:
        raise HTTPException(status_code=403, detail="User is disabled")
    if user is None:
        user = User(email=email, full_name=str(verified.get("name") or email), hashed_password=hash_password(token_urlsafe(32)), role="viewer", is_active=True, is_superuser=False)
        db.add(user)
        await db.flush()
        role_result = await db.execute(select(Role).where(Role.code == "payroll_viewer"))
        role = role_result.scalar_one_or_none()
        if role is not None:
            db.add(UserTenantRole(user_id=user.id, tenant_id=tenant_id, role_id=role.id, is_active=True))
    if identity is None:
        identity = ExternalIdentity(provider_id=provider.id, user_id=user.id, subject=subject, email_claim=email)
        db.add(identity)
    identity.last_login_at = datetime.now(UTC)
    if user.is_superuser:
        permissions = _SYSTEM_PERMISSION_CODES
    else:
        permissions = sorted(await _permission_codes_for_user(db, user.id, tenant_id))
    await db.commit()
    response.delete_cookie("oidc_state", path="/api/v1/auth/oidc")
    return TokenResponse(access_token=create_access_token(str(user.id), {"role": user.role, "tenant_id": str(tenant_id), "permissions": permissions, "mfa_verified": False}), refresh_token=create_refresh_token(str(user.id)), tenant_id=tenant_id, permissions=permissions, mfa_verified=False)
