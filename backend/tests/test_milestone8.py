"""Milestone 8 statutory payment coverage."""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient


def _employee_payload() -> dict[str, object]:
    token = uuid4().hex[:10]
    return {
        "first_name": "Milestone",
        "last_name": "Eight",
        "email": f"m8-{token}@example.com",
        "national_insurance_number": f"AB{uuid4().int % 1_000_000:06d}C",
        "tax_code": "NT",
        "employment_start_date": "2026-01-01",
        "job_title": "Statutory pay tester",
    }


def _employee_with_contract(
    client: TestClient,
    headers: dict[str, str],
    annual_salary: str = "62400.00",
    effective_to: str | None = None,
) -> dict[str, object]:
    employee = client.post("/api/v1/employees", json=_employee_payload(), headers=headers)
    assert employee.status_code == 201
    body = employee.json()
    contract_payload: dict[str, object] = {
        "employee_id": body["id"],
        "pay_frequency": "monthly",
        "contract_type": "permanent",
        "annual_salary": annual_salary,
        "weekly_hours": "37.50",
        "effective_from": "2026-01-01",
    }
    if effective_to is not None:
        contract_payload["effective_to"] = effective_to
    contract = client.post(
        "/api/v1/employment-contracts",
        json=contract_payload,
        headers=headers | {"Idempotency-Key": f"m8-contract-{uuid4()}"},
    )
    assert contract.status_code == 201
    return body


def test_statutory_rates_and_claim_permissions(client: TestClient, auth_headers: dict[str, str]) -> None:
    rates = client.get("/api/v1/statutory-payments/rates?tax_year=2026", headers=auth_headers)
    assert rates.status_code == 200
    assert {row["payment_type"] for row in rates.json()} == {"SSP", "SMP", "SPP"}
    smp_rate = next(row for row in rates.json() if row["payment_type"] == "SMP")
    assert Decimal(smp_rate["compensation_percentage"]) == Decimal("0.09")
    spp_rate = next(row for row in rates.json() if row["payment_type"] == "SPP")
    assert Decimal(spp_rate["earnings_threshold"]) == Decimal("129.00")


def test_milestone_reports_m8(client: TestClient) -> None:
    response = client.get("/api/v1/meta/milestone")
    assert response.status_code == 200
    assert response.json()["milestone"] == "9"


def test_ssp_claim_records_absence_and_uses_post_april_rule(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers)
    claim = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SSP",
            "claim_start_date": "2026-11-02",
            "claim_end_date": "2026-11-04",
            "qualifying_weekdays": [0, 1, 2, 3, 4],
            "evidence_reference": "FIT-8",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-ssp-{uuid4()}"},
    )
    assert claim.status_code == 201
    claim_id = claim.json()["id"]

    eligibility = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/eligibility",
        json={},
        headers=auth_headers,
    )
    assert eligibility.status_code == 200
    body = eligibility.json()
    assert body["eligible"] is True
    assert body["evidence"]["waiting_days"] == 0
    assert body["evidence"]["lower_earnings_limit_required"] is False

    second_episode = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/absence",
        json={
            "first_sick_date": "2026-11-10",
            "last_sick_date": "2026-11-11",
            "fit_note_reference": "FIT-8B",
        },
        headers=auth_headers,
    )
    assert second_episode.status_code == 200
    rechecked = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/eligibility",
        json={},
        headers=auth_headers,
    )
    assert rechecked.json()["evidence"]["absence_episode_count"] == 2
    refreshed_claim = client.get(
        f"/api/v1/statutory-payments/claims/{claim_id}", headers=auth_headers
    )
    assert refreshed_claim.json()["claim_start_date"] == "2026-11-02"
    assert refreshed_claim.json()["claim_end_date"] == "2026-11-11"

    approved = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/approve",
        json={},
        headers=auth_headers,
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_smp_eligibility_schedule_and_payroll_allocation(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers)
    claim = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SMP",
            "claim_start_date": "2026-11-01",
            "due_date": "2026-11-20",
            "intended_start_date": "2026-11-01",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-smp-{uuid4()}"},
    )
    assert claim.status_code == 201
    claim_id = claim.json()["id"]
    eligibility = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/eligibility",
        json={},
        headers=auth_headers,
    )
    assert eligibility.status_code == 200
    assert eligibility.json()["eligible"] is True
    assert Decimal(eligibility.json()["evidence"]["average_weekly_earnings"]) == Decimal("1200.00")

    approved = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/approve",
        json={},
        headers=auth_headers,
    )
    assert approved.status_code == 200
    assert approved.json()["tax_year"] == 2026

    schedule = client.get(
        f"/api/v1/statutory-payments/claims/{claim_id}/schedule",
        headers=auth_headers,
    )
    assert schedule.status_code == 200
    schedule_body = schedule.json()
    assert Decimal(schedule_body["weeks"][0]["weekly_rate"]) == Decimal("1080.00")
    assert Decimal(schedule_body["weeks"][5]["weekly_rate"]) == Decimal("1080.00")
    assert Decimal(schedule_body["weeks"][6]["weekly_rate"]) == Decimal("194.32")
    assert Decimal(schedule_body["total_compensation"]) == Decimal("0.00")
    assert Decimal(schedule_body["total_recoverable"]) == (
        Decimal(schedule_body["total_amount"]) * Decimal("0.92")
    ).quantize(Decimal("0.01"))

    run = client.post(
        "/api/v1/pay-runs",
        json={
            "tax_year": 2026,
            "period_number": 8,
            "pay_frequency": "monthly",
            "period_start": "2026-11-01",
            "period_end": "2026-11-30",
            "payment_date": "2026-11-30",
            "employee_ids": [employee["id"]],
        },
        headers=auth_headers,
    )
    assert run.status_code == 201
    run_body = run.json()
    line = run_body["lines"][0]
    assert run_body["calculation_version"] == "m8-statutory-v1"
    assert any(item["code"] == "SMP" and item["source"] == "statutory_payment" for item in line["items"])
    assert any(
        item["code"] == "STATUTORY_CONTRACT_OFFSET"
        and item["amount"].startswith("-")
        for item in line["items"]
    )
    statutory_line = next(item for item in line["items"] if item["code"] == "SMP")
    assert statutory_line["statutory_allocation_id"]
    assert statutory_line["statutory_calculation_hash"]
    allocations = client.get(
        f"/api/v1/statutory-payments/pay-runs/{run_body['id']}/allocations",
        headers=auth_headers,
    )
    assert allocations.status_code == 200
    assert Decimal(allocations.json()[0]["amount"]) > Decimal("0.00")
    assert allocations.json()[0]["calculation_hash"]
    assert allocations.json()[0]["pay_run_line_id"] == line["id"]
    historical = client.get(f"/api/v1/pay-runs/{run_body['id']}", headers=auth_headers)
    assert historical.status_code == 200
    historical_item = next(
        item for item in historical.json()["lines"][0]["items"] if item["code"] == "SMP"
    )
    assert historical_item["statutory_allocation_id"] == allocations.json()[0]["id"]

    ledger = client.get(f"/api/v1/pay-runs/{run_body['id']}/ledger", headers=auth_headers)
    assert ledger.status_code == 200
    ledger_allocation = ledger.json()[0]["payload"]["statutory_allocations"][0]
    assert ledger_allocation["pay_run_line_id"] == line["id"]
    ledger_item = next(
        item for item in ledger.json()[0]["payload"]["lines"][0]["items"] if item["code"] == "SMP"
    )
    assert ledger_item["statutory_allocation_id"] == ledger_allocation["allocation_id"]


def test_spp_enforces_average_weekly_earnings_threshold(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers, annual_salary="5200.00")
    claim = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SPP",
            "claim_start_date": "2026-11-20",
            "event_date": "2026-11-20",
            "due_date": "2026-11-20",
            "intended_start_date": "2026-11-20",
            "relationship_type": "partner",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-spp-{uuid4()}"},
    )
    assert claim.status_code == 201
    eligibility = client.post(
        f"/api/v1/statutory-payments/claims/{claim.json()['id']}/eligibility",
        json={},
        headers=auth_headers,
    )
    assert eligibility.status_code == 200
    assert eligibility.json()["eligible"] is False
    assert "below the statutory threshold" in eligibility.json()["reason"]
    assert Decimal(eligibility.json()["evidence"]["earnings_threshold"]) == Decimal("129.00")


def test_spp_requires_a_qualifying_relationship(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers)
    response = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SPP",
            "claim_start_date": "2026-11-20",
            "event_date": "2026-11-20",
            "due_date": "2026-11-20",
            "relationship_type": "colleague",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-invalid-spp-{uuid4()}"},
    )
    assert response.status_code == 422


def test_smp_rejects_employment_that_ended_before_qualifying_week(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers, effective_to="2026-07-31")
    claim = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SMP",
            "claim_start_date": "2026-11-01",
            "due_date": "2026-11-20",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-ended-contract-{uuid4()}"},
    )
    assert claim.status_code == 201
    eligibility = client.post(
        f"/api/v1/statutory-payments/claims/{claim.json()['id']}/eligibility",
        json={},
        headers=auth_headers,
    )
    assert eligibility.status_code == 200
    assert eligibility.json()["eligible"] is False
    assert "employment during the qualifying week" in eligibility.json()["reason"]


def test_smp_rate_boundary_allows_5_april_start(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers)
    claim = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SMP",
            "claim_start_date": "2026-04-05",
            "due_date": "2026-11-20",
            "intended_start_date": "2026-04-05",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-smp-boundary-{uuid4()}"},
    )
    assert claim.status_code == 201
    eligibility = client.post(
        f"/api/v1/statutory-payments/claims/{claim.json()['id']}/eligibility",
        json={},
        headers=auth_headers,
    )
    assert eligibility.status_code == 200
    assert eligibility.json()["eligible"] is True


def test_overlapping_active_statutory_claims_are_rejected(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers)
    first = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SSP",
            "claim_start_date": "2026-11-02",
            "claim_end_date": "2026-11-04",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-overlap-a-{uuid4()}"},
    )
    assert first.status_code == 201
    second = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SSP",
            "claim_start_date": "2026-11-04",
            "claim_end_date": "2026-11-06",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-overlap-b-{uuid4()}"},
    )
    assert second.status_code == 409


def test_smp_schedule_uses_lower_of_flat_rate_and_90_percent_awe(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers, annual_salary="6708.00")
    claim = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SMP",
            "claim_start_date": "2026-11-01",
            "due_date": "2026-11-20",
            "intended_start_date": "2026-11-01",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-smp-low-awe-{uuid4()}"},
    )
    assert claim.status_code == 201
    claim_id = claim.json()["id"]
    eligibility = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/eligibility",
        json={},
        headers=auth_headers,
    )
    assert eligibility.status_code == 200
    assert eligibility.json()["eligible"] is True
    assert eligibility.json()["evidence"]["qualifying_week"] == "2026-08-02"
    assert eligibility.json()["evidence"]["qualifying_week_end"] == "2026-08-08"

    schedule = client.get(
        f"/api/v1/statutory-payments/claims/{claim_id}/schedule",
        headers=auth_headers,
    )
    assert schedule.status_code == 200
    assert Decimal(schedule.json()["weeks"][0]["weekly_rate"]) == Decimal("116.10")
    assert Decimal(schedule.json()["weeks"][6]["weekly_rate"]) == Decimal("116.10")


def test_rejected_claim_can_be_corrected_and_reapproved(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers)
    claim = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "payment_type": "SSP",
            "claim_start_date": "2026-11-02",
            "claim_end_date": "2026-11-04",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-reject-{uuid4()}"},
    )
    assert claim.status_code == 201
    claim_id = claim.json()["id"]
    rejected = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/reject",
        json={"reason": "Awaiting fit note"},
        headers=auth_headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    updated = client.put(
        f"/api/v1/statutory-payments/claims/{claim_id}",
        json={"evidence_reference": "FIT-CORRECTED"},
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "draft"

    approved = client.post(
        f"/api/v1/statutory-payments/claims/{claim_id}/approve",
        json={},
        headers=auth_headers,
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_ssp_transition_absence_can_cross_6_april_2026(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    employee = _employee_with_contract(client, auth_headers)
    claim = client.post(
        "/api/v1/statutory-payments/claims",
        json={
            "employee_id": employee["id"],
            "tax_year": 2026,
            "payment_type": "SSP",
            "claim_start_date": "2026-03-30",
            "claim_end_date": "2026-04-08",
        },
        headers=auth_headers | {"Idempotency-Key": f"m8-transition-{uuid4()}"},
    )
    assert claim.status_code == 201
    eligibility = client.post(
        f"/api/v1/statutory-payments/claims/{claim.json()['id']}/eligibility",
        json={},
        headers=auth_headers,
    )
    assert eligibility.status_code == 200
    assert eligibility.json()["eligible"] is True
    assert eligibility.json()["evidence"]["transitional_absence"] is True
    assert eligibility.json()["evidence"]["started_before_2026_04_06"] is True
