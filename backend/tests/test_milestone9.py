"""Milestone 9 pension auto-enrolment and privileged-auth coverage."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from app.core.auth_mfa import totp_code, verify_totp
from app.core.database import AsyncSessionLocal, set_tenant_context
from app.core.payroll_framework import DEFAULT_TENANT_ID
from app.core.pension import DEFAULT_PERIOD_THRESHOLDS, _assess_worker
from app.core.pension_notices import build_notice, notice_type_for
from app.models.identity import MfaCredential, MfaRecoveryCode
from app.models.user import User
from app.schemas.pension import PensionPostponementCreate
from fastapi.testclient import TestClient
from sqlalchemy import delete, select


def _employee_payload() -> dict[str, object]:
    return {
        "first_name": "Milestone",
        "last_name": "Nine",
        "email": f"m9-{uuid4().hex[:10]}@example.com",
        "national_insurance_number": f"AB{uuid4().int % 1_000_000:06d}C",
        "tax_code": "1257L",
        "employment_start_date": "2026-01-01",
        "date_of_birth": "1990-01-01",
        "ordinarily_works_in_uk": True,
        "job_title": "Pension tester",
    }


def test_totp_has_clock_skew_window() -> None:
    secret = "JBSWY3DPEHPK3PXP"
    code = totp_code(secret, 1_700_000_000)
    assert verify_totp(secret, code, 1_700_000_000)
    assert verify_totp(secret, code, 1_700_000_030)
    assert not verify_totp(secret, "000000", 1_700_000_000)


def test_postponement_uses_calendar_three_month_limit() -> None:
    common = {"employee_id": uuid4(), "scheme_id": uuid4(), "start_date": "2026-01-31", "reason": "new starter"}
    valid = PensionPostponementCreate(**common, deferral_date="2026-04-30")
    assert valid.deferral_date.isoformat() == "2026-04-30"
    with pytest.raises(ValueError):
        PensionPostponementCreate(**common, deferral_date="2026-05-01")


def test_notice_type_and_six_week_deadline() -> None:
    assert notice_type_for("eligible", "eligible_jobholder") == "enrolment"
    assert notice_type_for("entitled", "entitled_worker") == "entitled"
    assert notice_type_for("incomplete", "incomplete") is None
    notice = build_notice(tenant_id=uuid4(), employee_id=uuid4(), notice_type="enrolment", worker_category="eligible_jobholder", trigger_date=date(2026, 1, 1))
    assert notice.due_date == date(2026, 2, 12)


def test_pension_trigger_is_inclusive() -> None:
    thresholds = {
        key: Decimal(value)
        for key, value in DEFAULT_PERIOD_THRESHOLDS["monthly"].items()
    }
    at_trigger = _assess_worker(
        date_of_birth=date(1990, 1, 1),
        ordinarily_works_in_uk=True,
        payment_date=date(2026, 12, 10),
        qualifying_pay=thresholds["trigger"],
        thresholds=thresholds,
    )
    below_trigger = _assess_worker(
        date_of_birth=date(1990, 1, 1),
        ordinarily_works_in_uk=True,
        payment_date=date(2026, 12, 10),
        qualifying_pay=thresholds["trigger"] - Decimal("0.01"),
        thresholds=thresholds,
    )
    assert at_trigger[:3] == ("eligible_jobholder", "eligible", True)
    assert below_trigger[:3] == ("non_eligible_jobholder", "non_eligible", False)


def test_pension_assessment_contribution_and_dry_run_submission(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    scheme = client.post(
        "/api/v1/pension/schemes",
        json={
            "provider_code": "dry_run",
            "name": "M9 test scheme",
            "scheme_reference": f"M9-{uuid4().hex[:8]}",
            "employee_rate": "0.05",
            "employer_rate": "0.03",
            "sandbox": True,
        },
        headers=auth_headers,
    )
    assert scheme.status_code == 201

    employee = client.post("/api/v1/employees", json=_employee_payload(), headers=auth_headers)
    assert employee.status_code == 201
    employee_body = employee.json()
    contract = client.post(
        "/api/v1/employment-contracts",
        json={
            "employee_id": employee_body["id"],
            "pay_frequency": "monthly",
            "contract_type": "permanent",
            "annual_salary": "62400.00",
            "weekly_hours": "37.50",
            "effective_from": "2026-01-01",
        },
        headers=auth_headers | {"Idempotency-Key": f"m9-contract-{uuid4()}"},
    )
    assert contract.status_code == 201

    pay_run = client.post(
        "/api/v1/pay-runs",
        json={
            "tax_year": 2026,
            "period_number": 1,
            "pay_frequency": "monthly",
            "period_start": "2026-11-11",
            "period_end": "2026-12-10",
            "payment_date": "2026-12-10",
            "employee_ids": [employee_body["id"]],
            "adjustments": [],
        },
        headers=auth_headers | {"Idempotency-Key": f"m9-payrun-{uuid4()}"},
    )
    assert pay_run.status_code == 201, pay_run.text
    line = pay_run.json()["lines"][0]
    assert Decimal(line["qualifying_earnings"]) == Decimal("3669.00")
    assert Decimal(line["employee_pension"]) == Decimal("183.45")
    assert Decimal(line["employer_pension"]) == Decimal("110.07")
    assert pay_run.json()["calculation_version"] == "m9-pension-v1"

    assessments = client.get("/api/v1/pension/assessments", headers=auth_headers)
    assert assessments.status_code == 200
    assert assessments.json()[0]["status"] == "eligible"
    memberships = client.get("/api/v1/pension/memberships", headers=auth_headers)
    assert memberships.status_code == 200
    membership = memberships.json()[0]
    assert membership["status"] == "active"

    contributions = client.get("/api/v1/pension/contributions", headers=auth_headers)
    assert contributions.status_code == 200
    assert len(contributions.json()) == 1
    assert contributions.json()[0]["pay_run_line_id"] == line["id"]

    opted_out = client.post(f"/api/v1/pension/memberships/{employee_body['id']}/opt-out", headers=auth_headers)
    assert opted_out.status_code == 200
    assert opted_out.json()["status"] == "opted_out"

    refund_run = client.post(
        "/api/v1/pay-runs",
        json={
            "tax_year": 2026,
            "period_number": 2,
            "pay_frequency": "monthly",
            "period_start": "2026-12-11",
            "period_end": "2027-01-10",
            "payment_date": "2027-01-10",
            "employee_ids": [employee_body["id"]],
            "adjustments": [],
        },
        headers=auth_headers | {"Idempotency-Key": f"m9-refund-run-{uuid4()}"},
    )
    assert refund_run.status_code == 201, refund_run.text
    refund_line = refund_run.json()["lines"][0]
    assert Decimal(refund_line["employee_pension"]) == Decimal("0.00")
    assert Decimal(refund_line["employer_pension"]) == Decimal("-110.07")
    refund_item = next(i for i in refund_line["items"] if i["code"] == "PENSION_REFUND")
    assert Decimal(refund_item["amount"]) == Decimal("183.45")

    opted_in = client.post(f"/api/v1/pension/memberships/{employee_body['id']}/opt-in", headers=auth_headers)
    assert opted_in.status_code == 200
    assert opted_in.json()["status"] == "active"

    submission_key = f"m9-submit-{uuid4()}"
    submission = client.post(
        "/api/v1/pension/submissions",
        json={"scheme_id": scheme.json()["id"], "pay_run_id": pay_run.json()["id"], "dry_run": True},
        headers=auth_headers | {"Idempotency-Key": submission_key},
    )
    assert submission.status_code == 201
    assert submission.json()["status"] == "accepted"

    replay = client.post(
        "/api/v1/pension/submissions",
        json={"scheme_id": scheme.json()["id"], "pay_run_id": pay_run.json()["id"], "dry_run": True},
        headers=auth_headers | {"Idempotency-Key": submission_key},
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == submission.json()["id"]

    live_attempt = client.post(
        "/api/v1/pension/submissions",
        json={"scheme_id": scheme.json()["id"], "pay_run_id": pay_run.json()["id"], "dry_run": False},
        headers=auth_headers | {"Idempotency-Key": f"m9-live-{uuid4()}"},
    )
    assert live_attempt.status_code == 409


def test_mfa_recovery_code_is_single_use(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    try:
        setup = client.post("/api/v1/auth/mfa/setup", headers=auth_headers)
        assert setup.status_code == 200
        secret = setup.json()["secret"]
        verify = client.post(
            "/api/v1/auth/mfa/verify",
            json={"code": totp_code(secret)},
            headers=auth_headers,
        )
        assert verify.status_code == 200
        recovery = verify.json()["recovery_codes"][0]

        first = client.post(
            "/api/v1/auth/login",
            json={
                "email": "admin@payrollfuturistic.co.uk",
                "password": "Admin12345!",
                "mfa_code": recovery,
            },
        )
        second = client.post(
            "/api/v1/auth/login",
            json={
                "email": "admin@payrollfuturistic.co.uk",
                "password": "Admin12345!",
                "mfa_code": recovery,
            },
        )
        assert first.status_code == 200
        assert second.status_code == 401
    finally:
        async def reset_mfa() -> None:
            async with AsyncSessionLocal() as db:
                await set_tenant_context(db, DEFAULT_TENANT_ID, is_superuser=True)
                user_result = await db.execute(
                    select(User).where(User.email == "admin@payrollfuturistic.co.uk")
                )
                user = user_result.scalar_one()
                credential_result = await db.execute(
                    select(MfaCredential).where(MfaCredential.user_id == user.id)
                )
                credential = credential_result.scalar_one_or_none()
                user.mfa_enabled = False
                if credential is not None:
                    await db.execute(
                        delete(MfaRecoveryCode).where(
                            MfaRecoveryCode.credential_id == credential.id
                        )
                    )
                    await db.delete(credential)
                await db.commit()

        # Run cleanup on the same AnyIO loop owned by TestClient. Creating a
        # second loop here leaves asyncpg connections attached to the test
        # client loop and makes PostgreSQL runs fail during teardown.
        client.portal.call(reset_mfa)
