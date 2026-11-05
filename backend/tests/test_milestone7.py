"""Milestone 7 RTI EPS, retry and reconciliation coverage."""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient

_NEXT_TAX_YEAR = 2090


def _unique_tax_year() -> int:
    global _NEXT_TAX_YEAR
    tax_year = _NEXT_TAX_YEAR
    _NEXT_TAX_YEAR += 1
    return tax_year


def _eps_payload(tax_year: int, tax_month: int = 1) -> dict[str, object]:
    period_start, period_end = _tax_month_dates(tax_year, tax_month)
    return {
        "environment": "sandbox",
        "tax_year": tax_year,
        "tax_month": tax_month,
        "period_start": period_start,
        "period_end": period_end,
        "no_payment_for_period": True,
        "period_of_inactivity_from": None,
        "period_of_inactivity_to": None,
        "employment_allowance_claim": True,
        "apprenticeship_levy_due_ytd": "0.00",
        "cis_deductions_suffered_ytd": "0.00",
        "smp_recovered_ytd": "0.00",
        "smp_compensation_ytd": "0.00",
        "spp_recovered_ytd": "0.00",
        "spp_compensation_ytd": "0.00",
        "sap_recovered_ytd": "0.00",
        "sap_compensation_ytd": "0.00",
        "shpp_recovered_ytd": "0.00",
        "shpp_compensation_ytd": "0.00",
        "spbp_recovered_ytd": "0.00",
        "spbp_compensation_ytd": "0.00",
        "force_replace_draft": True,
    }


def _tax_month_dates(tax_year: int, tax_month: int) -> tuple[str, str]:
    start_month = tax_month + 3
    start_year = tax_year
    if start_month > 12:
        start_month -= 12
        start_year += 1
    end_month = start_month + 1
    end_year = start_year
    if end_month > 12:
        end_month = 1
        end_year += 1
    return f"{start_year}-{start_month:02d}-06", f"{end_year}-{end_month:02d}-05"


def test_milestone_reports_m7(client: TestClient) -> None:
    response = client.get("/api/v1/meta/milestone")
    assert response.status_code == 200
    body = response.json()
    assert body["milestone"] == "9"
    assert body["title"] == "Pension Auto-enrolment and Enterprise Authentication"


def test_eps_draft_submit_poll_and_correction_flow(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = _unique_tax_year()
    payload = _eps_payload(tax_year)

    readiness = client.post("/api/v1/rti/eps/readiness", json=payload, headers=auth_headers)
    assert readiness.status_code == 200
    assert readiness.json()["ready"] is True

    draft = client.post(
        "/api/v1/rti/eps/draft",
        json=payload,
        headers=auth_headers | {"Idempotency-Key": f"m7-eps-{uuid4()}"},
    )
    assert draft.status_code == 201
    draft_body = draft.json()
    assert draft_body["submission_type"] == "EPS"
    assert draft_body["pay_run_id"] is None
    assert draft_body["tax_month"] == 1
    assert draft_body["message_class"] == "HMRC-PAYE-RTI-EPS"
    assert "EmployerPaymentSummary" in draft_body["redacted_xml_preview"]
    assert "EmployeePayment" not in draft_body["redacted_xml_preview"]

    eps_detail = client.get(
        f"/api/v1/rti/submissions/{draft_body['id']}/eps-detail",
        headers=auth_headers,
    )
    assert eps_detail.status_code == 200
    assert eps_detail.json()["no_payment_for_period"] is True

    submitted = client.post(
        f"/api/v1/rti/submissions/{draft_body['id']}/submit",
        json={"dry_run": True},
        headers=auth_headers,
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "accepted"

    polled = client.post(
        f"/api/v1/rti/submissions/{draft_body['id']}/poll",
        json={"dry_run": True},
        headers=auth_headers,
    )
    assert polled.status_code == 200
    assert polled.json()["status"] == "reconciled"

    reconciliation = client.get("/api/v1/rti/reconciliation", headers=auth_headers)
    assert reconciliation.status_code == 200
    assert any(
        item["submission_id"] == draft_body["id"] and item["status"] == "resolved"
        for item in reconciliation.json()
    )

    correction = client.post(
        f"/api/v1/rti/submissions/{draft_body['id']}/correction-draft",
        json={
            "reason": "Correct no-payment EPS values",
            "late_reporting_reason": "H",
            "force_replace_draft": True,
            "eps": {
                **payload,
                "cis_deductions_suffered_ytd": "25.00",
                "spp_recovered_ytd": "12.00",
                "spp_compensation_ytd": "1.00",
            },
        },
        headers=auth_headers,
    )
    assert correction.status_code == 201
    correction_body = correction.json()
    assert correction_body["submission_type"] == "EPS"
    assert correction_body["correction_of_submission_id"] == draft_body["id"]
    assert correction_body["status"] == "validated"

    correction_detail = client.get(
        f"/api/v1/rti/submissions/{correction_body['id']}/eps-detail",
        headers=auth_headers,
    )
    assert correction_detail.status_code == 200
    correction_json = correction_detail.json()
    assert Decimal(str(correction_json["cis_deductions_suffered_ytd"])) == Decimal("25.00")
    assert Decimal(str(correction_json["spp_recovered_ytd"])) == Decimal("12.00")


def test_retry_queue_processes_submission_without_breaking_evidence(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = _unique_tax_year()
    payload = _eps_payload(tax_year, tax_month=2)
    draft = client.post(
        "/api/v1/rti/eps/draft",
        json=payload,
        headers=auth_headers | {"Idempotency-Key": f"m7-retry-eps-{uuid4()}"},
    )
    assert draft.status_code == 201
    submission_id = draft.json()["id"]

    queued = client.post(
        f"/api/v1/rti/submissions/{submission_id}/retry",
        json={"reason": "Gateway timeout", "max_attempts": 3},
        headers=auth_headers,
    )
    assert queued.status_code == 200
    assert queued.json()["status"] == "queued"

    jobs = client.get("/api/v1/rti/retry-jobs", headers=auth_headers)
    assert jobs.status_code == 200
    assert any(job["submission_id"] == submission_id for job in jobs.json())

    processed = client.post(
        "/api/v1/rti/retry-jobs/process",
        json={"dry_run": True, "limit": 10},
        headers=auth_headers,
    )
    assert processed.status_code == 200
    assert processed.json()["processed"] >= 1
    assert processed.json()["accepted"] >= 1

    refreshed = client.get(f"/api/v1/rti/submissions/{submission_id}", headers=auth_headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["status"] in {"accepted", "reconciled"}

    events = client.get(
        f"/api/v1/rti/submissions/{submission_id}/events",
        headers=auth_headers,
    )
    assert events.status_code == 200
    event_types = [event["event_type"] for event in events.json()]
    assert "retry_queued" in event_types
    assert "retry_started" in event_types


def test_rejected_poll_requires_correction_not_retry(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = _unique_tax_year()
    payload = _eps_payload(tax_year, tax_month=3)
    draft = client.post(
        "/api/v1/rti/eps/draft",
        json=payload,
        headers=auth_headers | {"Idempotency-Key": f"m7-reject-eps-{uuid4()}"},
    )
    assert draft.status_code == 201
    submission_id = draft.json()["id"]

    submitted = client.post(
        f"/api/v1/rti/submissions/{submission_id}/submit",
        json={"dry_run": True},
        headers=auth_headers,
    )
    assert submitted.status_code == 200

    polled = client.post(
        f"/api/v1/rti/submissions/{submission_id}/poll",
        json={
            "dry_run": True,
            "hmrc_status": "rejected",
            "response_message": "HMRC rejected the EPS values.",
        },
        headers=auth_headers,
    )
    assert polled.status_code == 200
    assert polled.json()["status"] == "correction_required"

    retry = client.post(
        f"/api/v1/rti/submissions/{submission_id}/retry",
        json={"reason": "Try again", "max_attempts": 3},
        headers=auth_headers,
    )
    assert retry.status_code == 409

    correction = client.post(
        f"/api/v1/rti/submissions/{submission_id}/correction-draft",
        json={
            "reason": "Correct rejected EPS",
            "late_reporting_reason": "H",
            "force_replace_draft": True,
        },
        headers=auth_headers,
    )
    assert correction.status_code == 201
    assert correction.json()["correction_of_submission_id"] == submission_id
