"""RTI envelope encryption coverage."""
from __future__ import annotations

from app.core.rti_encryption import (
    decrypt_rti_xml_payload,
    encrypt_rti_xml_payload,
    is_encrypted_rti_xml_payload,
    rti_xml_payload_key_id,
)


def test_rti_xml_payload_is_encrypted_and_round_trips() -> None:
    payload = "<GovTalkMessage><Body><NINO>AB123456C</NINO></Body></GovTalkMessage>"

    encrypted = encrypt_rti_xml_payload(payload)

    assert encrypted != payload
    assert is_encrypted_rti_xml_payload(encrypted)
    assert encrypted.startswith(f"enc:v1:{rti_xml_payload_key_id()}:")
    assert "AB123456C" not in encrypted
    assert decrypt_rti_xml_payload(encrypted) == payload


def test_legacy_plaintext_rti_payloads_remain_readable() -> None:
    payload = "<GovTalkMessage><Body /></GovTalkMessage>"

    assert not is_encrypted_rti_xml_payload(payload)
    assert decrypt_rti_xml_payload(payload) == payload
