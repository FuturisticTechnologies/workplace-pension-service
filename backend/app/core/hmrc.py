"""HMRC client helpers for Milestone 6.

RTI FPS submissions still use HMRC's XML/GovTalk Transaction Engine path.
The OAuth helper is kept separate for later API Platform integrations and
does not store secrets outside the configured environment.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import uuid4
from xml.etree import ElementTree as ET

import httpx

from app.core.config import get_settings

_SENSITIVE_TAGS = {
    "NINO",
    "NationalInsuranceNumber",
    "SenderID",
    "Password",
    "IRmark",
}


@dataclass(frozen=True)
class HmrcOAuthToken:
    access_token: str
    token_type: str
    expires_in: int | None
    scope: str | None


class HmrcOAuthClient:
    """Minimal OAuth client for HMRC API Platform integrations."""

    def __init__(self, *, timeout: float = 15.0) -> None:
        self.settings = get_settings()
        self.timeout = timeout

    async def client_credentials_token(self, scope: str | None = None) -> HmrcOAuthToken:
        if not self.settings.hmrc_client_id_value or not self.settings.hmrc_client_secret_value:
            raise RuntimeError("HMRC OAuth client id/secret are not configured")

        data: dict[str, str] = {
            "grant_type": "client_credentials",
            "client_id": self.settings.hmrc_client_id_value,
            "client_secret": self.settings.hmrc_client_secret_value,
        }
        if scope:
            data["scope"] = scope

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(self.settings.hmrc_oauth_token_url, data=data)
            response.raise_for_status()
            body = response.json()
        return HmrcOAuthToken(
            access_token=str(body["access_token"]),
            token_type=str(body.get("token_type", "Bearer")),
            expires_in=body.get("expires_in"),
            scope=body.get("scope"),
        )


@dataclass(frozen=True)
class TransactionEngineResult:
    http_status: int
    response_code: str
    response_message: str
    response_body: str
    correlation_id: str | None = None
    conversation_id: str | None = None


class TransactionEngineClient:
    """Submit and poll XML payloads through HMRC's Transaction Engine endpoints."""

    def __init__(self, *, timeout: float = 30.0) -> None:
        self.timeout = timeout

    async def submit(self, xml_payload: str, endpoint_url: str) -> TransactionEngineResult:
        headers = {"Content-Type": "application/xml; charset=utf-8"}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                endpoint_url,
                content=xml_payload.encode("utf-8"),
                headers=headers,
            )
        response_code = _extract_status_code(response.text) or str(response.status_code)
        response_message = _extract_status_message(response.text) or response.reason_phrase
        return TransactionEngineResult(
            http_status=response.status_code,
            response_code=response_code,
            response_message=response_message,
            response_body=response.text,
            correlation_id=response.headers.get("x-correlation-id"),
            conversation_id=_extract_conversation_id(response.text),
        )

    async def poll(
        self,
        conversation_id: str,
        endpoint_url: str,
        *,
        correlation_id: str | None = None,
    ) -> TransactionEngineResult:
        headers = {"Content-Type": "application/xml; charset=utf-8"}
        request_xml = _build_poll_request(conversation_id, correlation_id)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                endpoint_url,
                content=request_xml.encode("utf-8"),
                headers=headers,
            )
        response_code = _extract_status_code(response.text) or str(response.status_code)
        response_message = _extract_status_message(response.text) or response.reason_phrase
        return TransactionEngineResult(
            http_status=response.status_code,
            response_code=response_code,
            response_message=response_message,
            response_body=response.text,
            correlation_id=response.headers.get("x-correlation-id"),
            conversation_id=_extract_conversation_id(response.text) or conversation_id,
        )


def dry_run_transaction_result(xml_hash: str) -> TransactionEngineResult:
    """Deterministic acceptance used for local validation and client demos."""

    return TransactionEngineResult(
        http_status=202,
        response_code="DRY_RUN_ACCEPTED",
        response_message=f"Dry-run accepted for XML hash {xml_hash[:12]}",
        response_body=(
            "<GovTalkMessage><GovTalkDetails><GovTalkErrors /></GovTalkDetails>"
            "<Body><DryRun status=\"accepted\" /></Body></GovTalkMessage>"
        ),
        correlation_id=f"dry-{xml_hash[:24]}",
        conversation_id=f"dry-conv-{xml_hash[24:40]}",
    )


def redact_xml(value: str) -> str:
    """Redact identifiers and secrets before storing payload previews or responses."""

    redacted = value
    for tag in _SENSITIVE_TAGS:
        redacted = _redact_tag(redacted, tag)
    return redacted


def redact_mapping(value: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow redacted copy suitable for audit payloads."""

    redacted: dict[str, Any] = {}
    for key, item in value.items():
        if key.lower() in {"nino", "national_insurance_number", "password", "secret"}:
            redacted[key] = "***REDACTED***"
        else:
            redacted[key] = item
    return redacted


def _redact_tag(value: str, tag: str) -> str:
    open_tag = f"<{tag}>"
    close_tag = f"</{tag}>"
    start = value.find(open_tag)
    while start != -1:
        content_start = start + len(open_tag)
        end = value.find(close_tag, content_start)
        if end == -1:
            break
        value = f"{value[:content_start]}***REDACTED***{value[end:]}"
        start = value.find(open_tag, end + len(close_tag))
    return value


def _extract_status_code(response_body: str) -> str | None:
    for tag in ("GatewayStatus", "StatusCode", "Code"):
        value = _extract_text(response_body, tag)
        if value:
            return value
    return None


def _extract_status_message(response_body: str) -> str | None:
    for tag in ("GatewayMessage", "StatusMessage", "Text"):
        value = _extract_text(response_body, tag)
        if value:
            return value
    return None


def _extract_conversation_id(response_body: str) -> str | None:
    return _extract_text(response_body, "ConversationID")


def _build_poll_request(conversation_id: str, correlation_id: str | None) -> str:
    root = ET.Element("GovTalkMessage")
    ET.SubElement(root, "EnvelopeVersion").text = "2.0"
    header = ET.SubElement(root, "Header")
    message_details = ET.SubElement(header, "MessageDetails")
    ET.SubElement(message_details, "Class").text = "HMRC-PAYE-RTI-POLL"
    ET.SubElement(message_details, "Qualifier").text = "request"
    ET.SubElement(message_details, "Function").text = "poll"
    poll_correlation_id = correlation_id or f"PP-{uuid4().hex[:28].upper()}"
    ET.SubElement(message_details, "CorrelationID").text = poll_correlation_id
    body = ET.SubElement(root, "Body")
    poll = ET.SubElement(body, "Poll")
    ET.SubElement(poll, "ConversationID").text = conversation_id
    return ET.tostring(root, encoding="unicode")


def _extract_text(response_body: str, tag: str) -> str | None:
    open_tag = f"<{tag}>"
    close_tag = f"</{tag}>"
    start = response_body.find(open_tag)
    if start == -1:
        return None
    content_start = start + len(open_tag)
    end = response_body.find(close_tag, content_start)
    if end == -1:
        return None
    return response_body[content_start:end].strip() or None
