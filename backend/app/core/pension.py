"""UK workplace-pension assessment and contribution rules for Milestone 9."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pension_notices import build_notice, notice_type_for
from app.models.employee import Employee
from app.models.payroll import PayPeriod
from app.models.pension import (
    PensionAssessment,
    PensionContribution,
    PensionMembership,
    PensionPostponement,
    PensionRateReference,
    PensionScheme,
)
from app.schemas.payroll import PayrollAdjustmentCreate, PayRunCreate

RULE_VERSION = "m9-2026-27-v1"
STATE_PENSION_AGE = 66
PERIOD_KEYS = {"weekly": "weekly", "fortnightly": "fortnightly", "four_weekly": "four_weekly", "monthly": "monthly"}
DEFAULT_PERIOD_THRESHOLDS = {
    "weekly": {"trigger": "192.00", "lower": "120.00", "upper": "967.00"},
    "fortnightly": {"trigger": "384.00", "lower": "240.00", "upper": "1934.00"},
    "four_weekly": {"trigger": "768.00", "lower": "480.00", "upper": "3867.00"},
    "monthly": {"trigger": "833.00", "lower": "520.00", "upper": "4189.00"},
}


def default_rate_row() -> dict[str, Any]:
    return {
        "tax_year": 2026,
        "effective_from": date(2026, 4, 6),
        "effective_to": date(2027, 4, 5),
        "annual_earnings_trigger": Decimal("10000.00"),
        "annual_lower_qualifying_earnings": Decimal("6240.00"),
        "annual_upper_qualifying_earnings": Decimal("50270.00"),
        "period_thresholds": DEFAULT_PERIOD_THRESHOLDS,
        "minimum_total_rate": Decimal("0.0800"),
        "minimum_employer_rate": Decimal("0.0300"),
        "source_reference": "The Pensions Regulator automatic enrolment thresholds 2026/27",
        "rule_version": RULE_VERSION,
    }


@dataclass(frozen=True)
class PensionCalculation:
    scheme_id: UUID | None
    qualifying_earnings: Decimal
    employee_rate: Decimal
    employer_rate: Decimal
    employee_amount: Decimal
    employer_amount: Decimal
    assessment_status: str
    worker_category: str
    rule_version: str
    contribution: PensionContribution | None = None


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _age_on(date_of_birth: date, on_date: date) -> int:
    return on_date.year - date_of_birth.year - (
        (on_date.month, on_date.day) < (date_of_birth.month, date_of_birth.day)
    )


def _add_months(value: date, months: int) -> date:
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    day = min(value.day, [31, 29 if year % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


def _thresholds(reference: PensionRateReference | None, frequency: str) -> dict[str, Decimal]:
    if reference is not None:
        configured = reference.period_thresholds.get(frequency)
        if configured:
            return {key: Decimal(str(value)) for key, value in configured.items()}
    fallback = DEFAULT_PERIOD_THRESHOLDS[frequency]
    return {key: Decimal(value) for key, value in fallback.items()}


def _hash_evidence(evidence: dict[str, Any]) -> str:
    canonical = json.dumps(evidence, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _assess_worker(
    *,
    date_of_birth: date | None,
    ordinarily_works_in_uk: bool,
    payment_date: date,
    qualifying_pay: Decimal,
    thresholds: dict[str, Decimal],
) -> tuple[str, str, bool, str]:
    """Return the statutory worker category and assessment decision."""
    if date_of_birth is None:
        return (
            "incomplete",
            "incomplete",
            False,
            "Date of birth is required before automatic-enrolment assessment",
        )
    if not ordinarily_works_in_uk:
        return (
            "outside_uk",
            "not_eligible",
            False,
            "Worker does not ordinarily work in the UK",
        )
    age = _age_on(date_of_birth, payment_date)
    if age < 16 or age > 74:
        return (
            "out_of_scope",
            "not_eligible",
            False,
            "Worker is outside the 16 to 74 age range",
        )
    if qualifying_pay < thresholds["lower"]:
        return (
            "entitled_worker",
            "entitled",
            False,
            "Qualifying earnings are below the lower qualifying-earnings level",
        )
    if age < 22 or age >= STATE_PENSION_AGE or qualifying_pay < thresholds["trigger"]:
        return (
            "non_eligible_jobholder",
            "non_eligible",
            False,
            "Worker is a jobholder but does not meet every eligible-jobholder criterion",
        )
    return (
        "eligible_jobholder",
        "eligible",
        True,
        "Age, UK working and earnings criteria are met",
    )


async def calculate_and_persist_pension(
    db: AsyncSession,
    tenant_id: UUID,
    employee: Employee,
    payload: PayRunCreate,
    pay_period: PayPeriod,
    pay_run_id: UUID,
    base_salary: Decimal,
    adjustments: list[PayrollAdjustmentCreate],
    statutory_earnings: Decimal,
    statutory_contract_pay_offset: Decimal,
    created_by_user_id: UUID | None,
) -> PensionCalculation:
    membership_result = await db.execute(
        select(PensionMembership)
        .where(
            PensionMembership.tenant_id == tenant_id,
            PensionMembership.employee_id == employee.id,
        )
        .order_by(PensionMembership.created_at.desc())
        .limit(1)
    )
    membership = membership_result.scalar_one_or_none()
    if membership is not None:
        scheme_result = await db.execute(
            select(PensionScheme).where(
                PensionScheme.tenant_id == tenant_id,
                PensionScheme.id == membership.scheme_id,
                PensionScheme.status == "active",
            )
        )
    else:
        scheme_result = await db.execute(
            select(PensionScheme)
            .where(PensionScheme.tenant_id == tenant_id, PensionScheme.status == "active")
            .order_by(PensionScheme.created_at)
            .limit(1)
        )
    scheme = scheme_result.scalar_one_or_none()
    if scheme is None:
        return PensionCalculation(None, Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), "not_configured", "not_assessed", RULE_VERSION)

    rate_result = await db.execute(
        select(PensionRateReference).where(
            PensionRateReference.tax_year == payload.tax_year,
            PensionRateReference.effective_from <= payload.payment_date,
            PensionRateReference.effective_to >= payload.payment_date,
        )
    )
    reference = rate_result.scalar_one_or_none()
    thresholds = _thresholds(reference, PERIOD_KEYS[payload.pay_frequency])
    qualifying_pay = max(
        Decimal("0.00"),
        base_salary
        + sum((item.amount for item in adjustments if item.item_type == "earning" and item.pensionable), Decimal("0.00"))
        + statutory_earnings
        - statutory_contract_pay_offset,
    )
    band_earnings = money(max(Decimal("0.00"), min(qualifying_pay, thresholds["upper"]) - thresholds["lower"]))

    postponement_result = await db.execute(
        select(PensionPostponement).where(
            PensionPostponement.tenant_id == tenant_id,
            PensionPostponement.employee_id == employee.id,
            PensionPostponement.scheme_id == scheme.id,
            PensionPostponement.status == "active",
            PensionPostponement.deferral_date > payload.payment_date,
        ).order_by(PensionPostponement.deferral_date.desc())
    )
    postponement = postponement_result.scalars().first()
    worker_category, assessment_status, trigger_met, reason = _assess_worker(
        date_of_birth=employee.date_of_birth,
        ordinarily_works_in_uk=employee.ordinarily_works_in_uk,
        payment_date=payload.payment_date,
        qualifying_pay=qualifying_pay,
        thresholds=thresholds,
    )

    if postponement is not None and membership is None and assessment_status == "eligible":
        assessment_status = "postponed"
        reason = f"Automatic enrolment postponed until {postponement.deferral_date.isoformat()}"

    evidence = {
        "frequency": payload.pay_frequency,
        "qualifying_pay": str(money(qualifying_pay)),
        "qualifying_earnings_band": str(band_earnings),
        "trigger": str(thresholds["trigger"]),
        "lower_level": str(thresholds["lower"]),
        "upper_level": str(thresholds["upper"]),
        "state_pension_age_assumption": STATE_PENSION_AGE,
        "payment_date": payload.payment_date.isoformat(),
    }
    existing_assessment = await db.execute(
        select(PensionAssessment).where(
            PensionAssessment.tenant_id == tenant_id,
            PensionAssessment.employee_id == employee.id,
            PensionAssessment.pay_period_id == pay_period.id,
        )
    )
    assessment = existing_assessment.scalar_one_or_none()
    if assessment is None:
        db.add(
            PensionAssessment(
                tenant_id=tenant_id,
                employee_id=employee.id,
                pay_period_id=pay_period.id,
                assessment_date=payload.payment_date,
                worker_category=worker_category,
                status=assessment_status,
                trigger_met=trigger_met,
                qualifying_earnings=band_earnings,
                rule_version=RULE_VERSION,
                reason=reason,
                evidence=evidence,
            )
        )
        notice_type = notice_type_for(assessment_status, worker_category)
        if notice_type is not None:
            db.add(
                build_notice(
                    tenant_id=tenant_id,
                    employee_id=employee.id,
                    notice_type=notice_type,
                    worker_category=worker_category,
                    trigger_date=payload.payment_date,
                )
            )

    if membership is None and assessment_status == "eligible":
        employee_rate = Decimal(str(scheme.employee_rate))
        employer_rate = Decimal(str(scheme.employer_rate))
        minimum_total = Decimal(str(reference.minimum_total_rate if reference else "0.0800"))
        minimum_employer = Decimal(str(reference.minimum_employer_rate if reference else "0.0300"))
        if employer_rate < minimum_employer or employee_rate + employer_rate < minimum_total:
            raise ValueError("Pension scheme rates do not meet the statutory minimum")
        membership = PensionMembership(
            tenant_id=tenant_id,
            employee_id=employee.id,
            scheme_id=scheme.id,
            status="active",
            enrolment_date=payload.payment_date,
            opt_out_deadline=payload.payment_date + timedelta(days=30),
            employee_rate=employee_rate,
            employer_rate=employer_rate,
            created_by_user_id=created_by_user_id,
        )
        db.add(membership)
        await db.flush()

    if membership is None or membership.status != "active":
        return PensionCalculation(scheme.id, band_earnings, Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), assessment_status, worker_category, RULE_VERSION)

    employee_rate = Decimal(str(membership.employee_rate))
    employer_rate = Decimal(str(membership.employer_rate))
    employee_amount = money(band_earnings * employee_rate)
    employer_amount = money(band_earnings * employer_rate)
    contribution_evidence = {
        **evidence,
        "scheme_id": str(scheme.id),
        "employee_rate": str(employee_rate),
        "employer_rate": str(employer_rate),
        "employee_amount": str(employee_amount),
        "employer_amount": str(employer_amount),
        "membership_id": str(membership.id),
    }
    contribution = PensionContribution(
            tenant_id=tenant_id,
            employee_id=employee.id,
            scheme_id=scheme.id,
            pay_run_id=pay_run_id,
            qualifying_earnings=band_earnings,
            employee_rate=employee_rate,
            employer_rate=employer_rate,
            employee_amount=employee_amount,
            employer_amount=employer_amount,
            total_amount=money(employee_amount + employer_amount),
            rule_version=RULE_VERSION,
            calculation_hash=_hash_evidence(contribution_evidence),
            evidence=contribution_evidence,
        )
    db.add(contribution)
    return PensionCalculation(scheme.id, band_earnings, employee_rate, employer_rate, employee_amount, employer_amount, assessment_status, worker_category, RULE_VERSION, contribution)
