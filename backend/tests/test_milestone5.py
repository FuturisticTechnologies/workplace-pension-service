"""Milestone 5 National Insurance calculation coverage."""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient


def _employee_payload(
    *,
    ni_category: str = "A",
    is_director: bool = False,
    director_ni_method: str = "annual",
    start_year: int = 2026,
) -> dict[str, object]:
    unique_number = uuid4().int % 1_000_000
    token = uuid4().hex[:10]
    payload: dict[str, object] = {
        "first_name": "Milestone",
        "last_name": "Five",
        "email": f"m5-{token}@example.com",
        "national_insurance_number": f"AB{unique_number:06d}C",
        "tax_code": "NT",
        "ni_category": ni_category,
        "employment_start_date": f"{start_year}-04-06",
        "job_title": "NI Tester",
    }
    if is_director:
        payload.update(
            {
                "is_director": True,
                "director_ni_method": director_ni_method,
                "director_appointment_date": f"{start_year}-04-06",
            }
        )
    return payload


def _create_employee_with_contract(
    client: TestClient,
    auth_headers: dict[str, str],
    *,
    annual_salary: str,
    ni_category: str = "A",
    is_director: bool = False,
    director_ni_method: str = "annual",
    start_year: int = 2026,
) -> dict[str, object]:
    employee = client.post(
        "/api/v1/employees",
        json=_employee_payload(
            ni_category=ni_category,
            is_director=is_director,
            director_ni_method=director_ni_method,
            start_year=start_year,
        ),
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
            "effective_from": f"{start_year}-04-06",
        },
        headers=auth_headers | {"Idempotency-Key": f"m5-contract-{uuid4()}"},
    )
    assert contract.status_code == 201
    return employee_body


def _pay_run_payload(employee_id: str, tax_year: int, period: int) -> dict[str, object]:
    return {
        "tax_year": tax_year,
        "period_number": period,
        "pay_frequency": "monthly",
        "period_start": f"{tax_year}-04-06",
        "period_end": f"{tax_year}-05-05",
        "payment_date": f"{tax_year}-04-30",
        "employee_ids": [employee_id],
    }


def test_standard_category_a_employee_and_employer_ni(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = 2051
    employee = _create_employee_with_contract(
        client,
        auth_headers,
        annual_salary="36000.00",
        start_year=tax_year,
    )

    response = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 1),
        headers=auth_headers,
    )

    assert response.status_code == 201
    body = response.json()
    line = body["lines"][0]
    assert Decimal(str(line["niable_pay"])) == Decimal("3000.00")
    assert Decimal(str(line["employee_ni"])) == Decimal("156.16")
    assert Decimal(str(line["employer_ni"])) == Decimal("387.45")
    assert Decimal(str(body["total_employee_ni"])) == Decimal("156.16")
    assert Decimal(str(body["total_employer_ni"])) == Decimal("387.45")
    assert Decimal(str(body["employer_payroll_cost"])) == Decimal("3387.45")
    assert {item["code"] for item in line["items"]} >= {"EE_NI", "ER_NI"}


def test_under_21_category_m_gets_employer_upper_secondary_relief(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = 2052
    employee = _create_employee_with_contract(
        client,
        auth_headers,
        annual_salary="36000.00",
        ni_category="M",
        start_year=tax_year,
    )

    response = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 1),
        headers=auth_headers,
    )

    assert response.status_code == 201
    line = response.json()["lines"][0]
    assert line["ni_category"] == "M"
    assert Decimal(str(line["employee_ni"])) == Decimal("156.16")
    assert Decimal(str(line["employer_ni"])) == Decimal("0.00")
    assert Decimal(str(line["ni_upper_earnings_limit"])) == Decimal("4189.00")


def test_state_pension_category_c_has_no_employee_ni(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = 2053
    employee = _create_employee_with_contract(
        client,
        auth_headers,
        annual_salary="36000.00",
        ni_category="C",
        start_year=tax_year,
    )

    response = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 1),
        headers=auth_headers,
    )

    assert response.status_code == 201
    line = response.json()["lines"][0]
    assert line["ni_category"] == "C"
    assert Decimal(str(line["employee_ni"])) == Decimal("0.00")
    assert Decimal(str(line["employer_ni"])) == Decimal("387.45")


def test_director_annual_method_uses_year_to_date_earnings(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    tax_year = 2054
    employee = _create_employee_with_contract(
        client,
        auth_headers,
        annual_salary="60000.00",
        is_director=True,
        start_year=tax_year,
    )

    first = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 1),
        headers=auth_headers,
    )
    assert first.status_code == 201
    first_line = first.json()["lines"][0]
    assert first_line["ni_calculation_basis"] == "director_annual"
    assert Decimal(str(first_line["employee_ni"])) == Decimal("0.00")
    assert Decimal(str(first_line["employer_ni"])) == Decimal("0.00")

    second = client.post(
        "/api/v1/pay-runs",
        json=_pay_run_payload(employee["id"], tax_year, 2)
        | {
            "period_start": f"{tax_year}-05-06",
            "period_end": f"{tax_year}-06-05",
            "payment_date": f"{tax_year}-05-31",
        },
        headers=auth_headers,
    )
    assert second.status_code == 201
    second_line = second.json()["lines"][0]
    assert Decimal(str(second_line["niable_pay"])) == Decimal("5000.00")
    assert Decimal(str(second_line["employee_ni_due_to_date"])) == Decimal("0.00")
    assert Decimal(str(second_line["employer_ni_due_to_date"])) == Decimal("750.00")
    assert Decimal(str(second_line["employer_ni"])) == Decimal("750.00")
