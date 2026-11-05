"""Dependency-free TOTP and encrypted secret helpers for Milestone 9."""
from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import time
from secrets import token_bytes, token_hex
from urllib.parse import quote

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _fernet() -> Fernet:
    settings = get_settings()
    raw = settings.auth_encryption_key_value.strip()
    if len(raw) < 32:
        raw = base64.urlsafe_b64encode(hashlib.sha256(settings.app_secret_key_value.encode()).digest()).decode()
    elif len(raw) != 44:
        raw = base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()).decode()
    return Fernet(raw.encode("ascii"))


def encrypt_auth_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode("ascii")


def decrypt_auth_secret(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode("ascii")).decode()


def new_totp_secret() -> str:
    return base64.b32encode(token_bytes(20)).decode("ascii").rstrip("=")


def totp_code(secret: str, at_time: int | None = None) -> str:
    timestamp = int(at_time if at_time is not None else time.time()) // 30
    padded = secret + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded.upper())
    digest = hmac.new(key, struct.pack(">Q", timestamp), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def verify_totp(secret: str, code: str, at_time: int | None = None) -> bool:
    if len(code) != 6 or not code.isdigit():
        return False
    current = int(at_time if at_time is not None else time.time())
    return any(hmac.compare_digest(totp_code(secret, current + delta), code) for delta in (-30, 0, 30))


def totp_uri(secret: str, email: str, issuer: str = "PayrollFuturistic") -> str:
    return (
        f"otpauth://totp/{quote(issuer)}:{quote(email)}?secret={quote(secret)}"
        f"&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"
    )


def recovery_code() -> str:
    return token_hex(5).upper()


def hash_recovery_code(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()
