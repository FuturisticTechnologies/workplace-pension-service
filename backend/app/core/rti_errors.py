"""RTI submission status and error classification helpers."""
from __future__ import annotations

RETRYABLE_RESPONSE_CODES = {
    "TRANSMISSION_ERROR",
    "TIMEOUT",
    "SERVICE_UNAVAILABLE",
    "GATEWAY_TIMEOUT",
    "PENDING",
}

TERMINAL_STATUSES = {"accepted", "rejected", "reconciled"}


def is_retryable_submission(status: str, response_code: str | None) -> bool:
    return status in {"errored", "retry_pending"} or (
        status == "submitted" and (response_code or "").upper() in RETRYABLE_RESPONSE_CODES
    )


def classify_hmrc_status(http_status: int | None, response_code: str | None) -> str:
    normalized = (response_code or "").upper()
    if normalized in {"ACCEPTED", "OK", "DRY_RUN_ACCEPTED"}:
        return "accepted"
    if normalized in RETRYABLE_RESPONSE_CODES:
        return "retry_pending"
    if http_status is not None and 500 <= http_status <= 599:
        return "retry_pending"
    if normalized:
        return "rejected"
    return "submitted"
