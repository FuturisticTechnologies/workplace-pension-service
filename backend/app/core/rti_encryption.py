"""Encryption helpers for stored RTI XML envelopes."""
from __future__ import annotations

import base64
from hashlib import sha256

from cryptography.fernet import Fernet

from app.core.config import get_settings

_PAYLOAD_PREFIX = "enc:v1:"
_KEY_ID_LENGTH = 12


def encrypt_rti_xml_payload(xml_payload: str) -> str:
    """Encrypt a full RTI XML envelope before database storage."""
    if xml_payload.startswith(_PAYLOAD_PREFIX):
        return xml_payload
    key_source = _key_source()
    token = _fernet(key_source).encrypt(xml_payload.encode("utf-8")).decode("ascii")
    return f"{_PAYLOAD_PREFIX}{_key_id(key_source)}:{token}"


def decrypt_rti_xml_payload(stored_payload: str) -> str:
    """Return plaintext XML for transmission, with fallback for legacy M6 rows."""
    if not stored_payload.startswith(_PAYLOAD_PREFIX):
        return stored_payload
    token_part = stored_payload[len(_PAYLOAD_PREFIX) :]
    if ":" in token_part:
        maybe_key_id, token_part = token_part.split(":", 1)
        if len(maybe_key_id) != _KEY_ID_LENGTH:
            token_part = f"{maybe_key_id}:{token_part}"
    return _fernet(_key_source()).decrypt(token_part.encode("ascii")).decode("utf-8")


def is_encrypted_rti_xml_payload(stored_payload: str) -> bool:
    return stored_payload.startswith(_PAYLOAD_PREFIX)


def rti_xml_payload_key_id() -> str:
    return _key_id(_key_source())


def _key_source() -> str:
    settings = get_settings()
    source = settings.rti_envelope_encryption_key_value.strip() or settings.app_secret_key_value
    if settings.app_env == "production" and not settings.rti_envelope_encryption_key_value.strip():
        raise RuntimeError("RTI_ENVELOPE_ENCRYPTION_KEY is required in production")
    return source


def _fernet(source: str) -> Fernet:
    digest = sha256(source.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def _key_id(source: str) -> str:
    return sha256(source.encode("utf-8")).hexdigest()[:_KEY_ID_LENGTH]
