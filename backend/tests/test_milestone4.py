"""Milestone 4 PAYE calculation and tax-code history coverage."""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient


def _employee_payload(tax_code: str = "1257L", *, start_year: int = 2026) -> dict[str, object]:
    unique_number = uuid4().int % 1_000_000
    token = uuid4().hex[:10]
    return {
        "first_name": "Milestone",
        "last_name": "Four",
        "email": f"m4-{token}@example.com",
        "national_insurance_number": f"AB{unique_number:06d}C",
        "tax_code": tax_code,
        "employment_start_date": f"{start_year}-01-01",
        "job_title": "PAYE Tester",
    }


def _create_employee_with_contract(
    client: TestClient,
    auth_headers: dict[str, str],
    *,
    annual_salary: str,
    tax_code: str = "1257L",
    start_year: int = 2026,
) -> dict[str, object]:
    employee = client.post(
        "/api/v1/employees",
        json=_employee_payload(tax_code, start_year=start_year),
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
            "annual_salary": annual_salary,
            "weekly_hours": "37.50",
            "effective_from": f"{start_year}-01-01",
        },
        headers=auth_headers | {"Idempotency-Key": f"m4-contract-{uuid4()}"},
    )
    assert contract.status_code == 201
    return employee_body


def _pay_run_payload(employee_id: str, tax_year: int, period: int) -> dict[str, object]:
    return {
        "tax_year": tax_year,
        "period_number": period,
        "pay_frequency": "monthly",
        "period_start": f"{tax_year}-04-01",
        "period_end": f"{tax_year}-04-30",
        "payment_date": f"{tax_year}-04-30",
        "employee_ids": [employee_id],
    }


def test_br_tax_code_history_applies_flat_basic_rate(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = 2041
    employee = _create_employee_with_contract(
        client,
        auth_headers,
        annual_salary="36000.00",
        start_year=tax_year,
    )

    change = client.post(
        "/api/v1/tax-code-history",
        json={
            "employee_id": employee["id"],
            "tax_code": "BR",
            "effective_from": f"{tax_year}-04-01",
            "source": "hmrc_notice",
            "notice_reference": f"BR-{uuid4().hex[:8]}",
        },
        headers=auth_headers | {"Idempotency-Key": f"m4-tax-code-{uuid4()}"},
    )
    assert change.status_code == 201
    assert change.json()["tax_code"] == "BR"

    pay_run = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 1),
        headers=auth_headers,
    )
    assert pay_run.status_code == 201
    body = pay_run.json()
    line = body["lines"][0]
    assert Decimal(str(body["gross_earnings"])) == Decimal("3000.00")
    assert Decimal(str(body["total_paye_tax"])) == Decimal("600.00")
    assert Decimal(str(body["total_employee_ni"])) == Decimal("156.16")
    assert Decimal(str(body["total_employer_ni"])) == Decimal("387.45")
    assert Decimal(str(body["total_deductions"])) == Decimal("756.16")
    assert Decimal(str(body["net_pay"])) == Decimal("2243.84")
    assert line["tax_code"] == "BR"
    assert line["tax_basis"] == "non_cumulative"
    assert Decimal(str(line["paye_tax"])) == Decimal("600.00")
    assert {item["code"] for item in line["items"]} >= {"BASIC", "PAYE"}

    history = client.get(
        f"/api/v1/tax-code-history?employee_id={employee['id']}",
        headers=auth_headers,
    )
    assert history.status_code == 200
    assert next(row["tax_code"] for row in history.json()) == "BR"


def test_cumulative_paye_uses_previous_period_ytd(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = 2042
    employee = _create_employee_with_contract(
        client,
        auth_headers,
        annual_salary="42000.00",
        start_year=tax_year,
    )

    first = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 1),
        headers=auth_headers,
    )
    assert first.status_code == 201
    first_line = first.json()["lines"][0]
    assert Decimal(str(first_line["taxable_pay"])) == Decimal("3500.00")
    assert Decimal(str(first_line["tax_allowance"])) == Decimal("1047.50")
    assert Decimal(str(first_line["paye_tax"])) == Decimal("490.50")

    second = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 2)
        | {
            "period_start": f"{tax_year}-05-01",
            "period_end": f"{tax_year}-05-31",
            "payment_date": f"{tax_year}-05-31",
        },
        headers=auth_headers,
    )
    assert second.status_code == 201
    second_line = second.json()["lines"][0]
    assert Decimal(str(second_line["taxable_pay"])) == Decimal("3500.00")
    assert Decimal(str(second_line["tax_paid_to_date"])) == Decimal("490.50")
    assert Decimal(str(second_line["tax_due_to_date"])) == Decimal("981.00")
    assert Decimal(str(second_line["paye_tax"])) == Decimal("490.50")


def test_k_code_paye_is_capped_at_half_gross_pay(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = 2043
    employee = _create_employee_with_contract(
        client,
        auth_headers,
        annual_salary="12000.00",
        tax_code="K9999",
        start_year=tax_year,
    )

    response = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 1),
        headers=auth_headers,
    )
    assert response.status_code == 201
    line = response.json()["lines"][0]
    assert line["tax_code"] == "K9999"
    assert Decimal(str(line["gross_pay"])) == Decimal("1000.00")
    assert Decimal(str(line["tax_allowance"])) == Decimal("-8333.33")
    assert Decimal(str(line["paye_tax"])) == Decimal("500.00")
    assert Decimal(str(line["employee_ni"])) == Decimal("0.00")
    assert Decimal(str(line["net_pay"])) == Decimal("500.00")
