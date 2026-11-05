"""Milestone 6 RTI/FPS integration coverage."""
from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

_NEXT_TAX_YEAR = 2091


def _unique_tax_year() -> int:
    global _NEXT_TAX_YEAR
    tax_year = _NEXT_TAX_YEAR
    _NEXT_TAX_YEAR += 1
    return tax_year


def _employee_payload(*, tax_year: int = 2091, ni_category: str = "A") -> dict[str, object]:
    unique_number = (uuid4().int % 900_000) + 100_000
    token = uuid4().hex[:10]
    return {
        "first_name": "Milestone",
        "last_name": "Six",
        "email": f"m6-{token}@example.com",
        "national_insurance_number": f"AB{unique_number:06d}C",
        "tax_code": "NT",
        "ni_category": ni_category,
        "employment_start_date": f"{tax_year}-04-06",
        "job_title": "RTI Tester",
    }


def _create_employee_with_contract(
    client: TestClient,
    auth_headers: dict[str, str],
    *,
    tax_year: int = 2091,
    ni_category: str = "A",
) -> dict[str, object]:
    employee = client.post(
        "/api/v1/employees",
        json=_employee_payload(tax_year=tax_year, ni_category=ni_category),
        headers=auth_headers,
    )
    assert employee.status_code == 201
    employee_body = employee.json()
    contract = client.post(
        "/api/v1/employment-contracts",
        json={
            "employee_id": employee_body["id"],
            "pay_frequency": "monthly",
            "contract_type": "permanent",
            "annual_salary": "48000.00",
            "weekly_hours": "37.50",
            "effective_from": f"{tax_year}-04-06",
        },
        headers=auth_headers | {"Idempotency-Key": f"m6-contract-{uuid4()}"},
    )
    assert contract.status_code == 201
    return employee_body


def _create_pay_run(
    client: TestClient,
    auth_headers: dict[str, str],
    employee_id: str,
    *,
    tax_year: int = 2091,
) -> dict[str, object]:
    response = client.post(
        "/api/v1/pay-runs",
        json={
            "tax_year": tax_year,
            "period_number": 1,
            "pay_frequency": "monthly",
            "period_start": f"{tax_year}-04-06",
            "period_end": f"{tax_year}-05-05",
            "payment_date": f"{tax_year}-04-30",
            "employee_ids": [employee_id],
        },
        headers=auth_headers | {"Idempotency-Key": f"m6-pay-run-{uuid4()}"},
    )
    assert response.status_code == 201
    return response.json()


def _complete_profile_payload(employee_number: str) -> dict[str, object]:
    return {
        "title": "Ms",
        "date_of_birth": "1990-01-15",
        "gender": "F",
        "address_line_1": "10 Compliance Street",
        "address_line_2": "Payroll Quarter",
        "city": "London",
        "county": "Greater London",
        "postcode": "SW1A1AA",
        "country": "GB",
        "payroll_id": employee_number,
        "irregular_payment_pattern": False,
        "hours_normally_worked": "D",
        "starter_declaration": "A",
    }


def test_milestone_reports_current_delivery(client: TestClient) -> None:
    response = client.get("/api/v1/meta/milestone")
    assert response.status_code == 200
    body = response.json()
    assert body["milestone"] == "9"
    assert body["title"] == "Pension Auto-enrolment and Enterprise Authentication"


def test_rti_endpoints_require_authentication(client: TestClient) -> None:
    response = client.get("/api/v1/rti/submissions")
    assert response.status_code == 401


def test_framework_exposes_m6_rti_catalogs(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    response = client.get("/api/v1/framework", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert {item["code"] for item in body["hmrc_environments"]} == {
        "sandbox",
        "production",
    }
    assert {item["code"] for item in body["rti_hours_bands"]} >= {"A", "D", "E"}
    assert {item["code"] for item in body["rti_starter_declarations"]} == {
        "A",
        "B",
        "C",
    }
    assert {item["code"] for item in body["rti_late_reporting_reasons"]} >= {"A", "H"}


def test_fps_readiness_requires_employee_rti_profile(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = _unique_tax_year()
    employee = _create_employee_with_contract(client, auth_headers, tax_year=tax_year)
    pay_run = _create_pay_run(client, auth_headers, str(employee["id"]), tax_year=tax_year)

    response = client.get(
        f"/api/v1/rti/readiness/pay-runs/{pay_run['id']}",
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is False
    assert body["issue_count"] >= 1
    assert any(issue["code"] == "RTI_PROFILE_MISSING" for issue in body["issues"])


def test_fps_draft_and_dry_run_submission_capture_redacted_evidence(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = _unique_tax_year()
    employee = _create_employee_with_contract(client, auth_headers, tax_year=tax_year)
    pay_run = _create_pay_run(client, auth_headers, str(employee["id"]), tax_year=tax_year)
    profile = client.put(
        f"/api/v1/rti/employee-profiles/{employee['id']}",
        json=_complete_profile_payload(str(employee["employee_number"])),
        headers=auth_headers,
    )
    assert profile.status_code == 200

    profile_rows = client.get("/api/v1/rti/employee-profiles", headers=auth_headers)
    assert profile_rows.status_code == 200
    matching_profile = next(
        row for row in profile_rows.json() if row["employee_id"] == employee["id"]
    )
    assert matching_profile["national_insurance_number_mask"].startswith("***")
    assert employee["national_insurance_number"] not in str(profile_rows.json())

    ready = client.get(
        f"/api/v1/rti/readiness/pay-runs/{pay_run['id']}",
        headers=auth_headers,
    )
    assert ready.status_code == 200
    assert ready.json()["ready"] is True

    draft = client.post(
        f"/api/v1/rti/fps/pay-runs/{pay_run['id']}/draft",
        json={"environment": "sandbox", "force_replace_draft": True},
        headers=auth_headers | {"Idempotency-Key": f"m6-fps-draft-{uuid4()}"},
    )
    assert draft.status_code == 201
    draft_body = draft.json()
    assert draft_body["status"] == "validated"
    assert draft_body["submission_type"] == "FPS"
    assert draft_body["xml_hash"]
    assert draft_body["irmark"]
    assert "***REDACTED***" in draft_body["redacted_xml_preview"]
    assert employee["national_insurance_number"] not in draft_body["redacted_xml_preview"]

    submitted = client.post(
        f"/api/v1/rti/submissions/{draft_body['id']}/submit",
        json={"dry_run": True},
        headers=auth_headers,
    )
    assert submitted.status_code == 200
    submitted_body = submitted.json()
    assert submitted_body["status"] == "accepted"
    assert submitted_body["hmrc_response_code"] == "DRY_RUN_ACCEPTED"
    assert submitted_body["submitted_at"] is not None
    assert submitted_body["accepted_at"] is not None

    attempts = client.get(
        f"/api/v1/rti/submissions/{draft_body['id']}/attempts",
        headers=auth_headers,
    )
    assert attempts.status_code == 200
    assert attempts.json()[0]["response_code"] == "DRY_RUN_ACCEPTED"

    events = client.get(
        f"/api/v1/rti/submissions/{draft_body['id']}/events",
        headers=auth_headers,
    )
    assert events.status_code == 200
    event_types = [event["event_type"] for event in events.json()]
    assert event_types == ["draft_created", "submitted", "accepted"]


def test_live_submission_requires_explicit_configuration(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = _unique_tax_year()
    employee = _create_employee_with_contract(client, auth_headers, tax_year=tax_year)
    pay_run = _create_pay_run(client, auth_headers, str(employee["id"]), tax_year=tax_year)
    profile = client.put(
        f"/api/v1/rti/employee-profiles/{employee['id']}",
        json=_complete_profile_payload(str(employee["employee_number"])),
        headers=auth_headers,
    )
    assert profile.status_code == 200
    draft = client.post(
        f"/api/v1/rti/fps/pay-runs/{pay_run['id']}/draft",
        json={"environment": "production"},
        headers=auth_headers | {"Idempotency-Key": f"m6-fps-prod-{uuid4()}"},
    )
    assert draft.status_code == 201

    submitted = client.post(
        f"/api/v1/rti/submissions/{draft.json()['id']}/submit",
        json={"dry_run": False},
        headers=auth_headers,
    )

    assert submitted.status_code == 403
    assert "Live HMRC submissions are disabled" in submitted.text


def test_non_dry_run_submission_requires_configured_hmrc_connection(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = _unique_tax_year()
    employee = _create_employee_with_contract(client, auth_headers, tax_year=tax_year)
    pay_run = _create_pay_run(client, auth_headers, str(employee["id"]), tax_year=tax_year)
    profile = client.put(
        f"/api/v1/rti/employee-profiles/{employee['id']}",
        json=_complete_profile_payload(str(employee["employee_number"])),
        headers=auth_headers,
    )
    assert profile.status_code == 200
    draft = client.post(
        f"/api/v1/rti/fps/pay-runs/{pay_run['id']}/draft",
        json={"environment": "sandbox"},
        headers=auth_headers | {"Idempotency-Key": f"m6-fps-sandbox-{uuid4()}"},
    )
    assert draft.status_code == 201

    submitted = client.post(
        f"/api/v1/rti/submissions/{draft.json()['id']}/submit",
        json={"dry_run": False},
        headers=auth_headers,
    )

    assert submitted.status_code == 409
    assert "Configured HMRC connection" in submitted.text
