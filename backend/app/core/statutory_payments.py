"""Milestone 8 statutory payment rules and payroll allocation service.

The service keeps statutory pay calculation evidence separate from payroll
totals. Approved allocations are then represented as ordinary payroll
earnings (SSP/SMP/SPP) so PAYE, NI, ledgers and RTI continue to use the M1-M7
calculation path.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.employee import Employee
from app.models.employment import EmploymentContract
from app.models.payroll import PayPeriod, PayrollRun, PayrollRunLine
from app.models.statutory_payments import (
    SicknessAbsenceEpisode,
    StatutoryPaymentAllocation,
    StatutoryPaymentClaim,
    StatutoryPaymentRateReference,
)
from app.models.tenant import Tenant
from app.schemas.payroll import PayRunCreate
from app.schemas.statutory_payments import SPP_RELATIONSHIPS

M8_RULE_VERSION = "m8-2026-27-v1"
SSP_RULE_CHANGE_DATE = date(2026, 4, 6)
MONEY_QUANTUM = Decimal("0.01")

RATE_ROWS: tuple[dict[str, Any], ...] = (
    {
        "tax_year": 2026,
        "payment_type": "SSP",
        "effective_from": date(2026, 4, 6),
        "effective_to": date(2027, 4, 5),
        "standard_weekly_rate": Decimal("123.25"),
        "earnings_percentage": Decimal("0.80"),
        "earnings_threshold": Decimal("0.00"),
        "max_weeks": 28,
        "recovery_percentage": Decimal("0.00"),
        "compensation_percentage": Decimal("0.00"),
        "source_reference": "GOV.UK rates and thresholds for employers 2026 to 2027",
    },
    {
        "tax_year": 2026,
        "payment_type": "SMP",
        "effective_from": date(2026, 4, 5),
        "effective_to": date(2027, 4, 5),
        "standard_weekly_rate": Decimal("194.32"),
        "earnings_percentage": Decimal("0.90"),
        "earnings_threshold": Decimal("129.00"),
        "max_weeks": 39,
        "recovery_percentage": Decimal("0.92"),
        "compensation_percentage": Decimal("0.09"),
        "source_reference": "GOV.UK rates and thresholds for employers 2026 to 2027",
    },
    {
        "tax_year": 2026,
        "payment_type": "SPP",
        "effective_from": date(2026, 4, 6),
        "effective_to": date(2027, 4, 5),
        "standard_weekly_rate": Decimal("194.32"),
        "earnings_percentage": Decimal("0.90"),
        "earnings_threshold": Decimal("129.00"),
        "max_weeks": 2,
        "recovery_percentage": Decimal("0.92"),
        "compensation_percentage": Decimal("0.09"),
        "source_reference": "GOV.UK rates and thresholds for employers 2026 to 2027",
    },
)


@dataclass(frozen=True)
class StatutoryCalculation:
    amount: Decimal
    recoverable_amount: Decimal
    compensation_amount: Decimal
    eligible_days: int
    weeks_paid: Decimal
    weekly_rate: Decimal
    daily_rate: Decimal
    evidence: dict[str, Any]


def money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def _week_sunday(value: date) -> date:
    """Return the Sunday at the start of the UK Sunday-to-Saturday week."""
    return value - timedelta(days=(value.weekday() + 1) % 7)


def _qualifying_week(due_date: date) -> tuple[date, date]:
    """Return the statutory qualifying week bounds for an expected due date."""
    week_start = _week_sunday(due_date) - timedelta(weeks=15)
    return week_start, week_start + timedelta(days=6)


def _tax_year_start(tax_year: int, payment_type: str) -> date:
    """Return the statutory payment year boundary for the selected payment type."""
    return date(tax_year, 4, 5 if payment_type == "SMP" else 6)


async def _contract_covers_date(
    db: AsyncSession,
    employee: Employee,
    value: date,
) -> bool:
    result = await db.execute(
        select(EmploymentContract.id)
        .where(
            EmploymentContract.employee_id == employee.id,
            EmploymentContract.tenant_id == employee.tenant_id,
            EmploymentContract.is_primary.is_(True),
            EmploymentContract.effective_from <= value,
            or_(
                EmploymentContract.effective_to.is_(None),
                EmploymentContract.effective_to >= value,
            ),
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def _contract_covers_window(
    db: AsyncSession,
    employee: Employee,
    window_start: date,
    window_end: date,
) -> bool:
    result = await db.execute(
        select(EmploymentContract.id)
        .where(
            EmploymentContract.employee_id == employee.id,
            EmploymentContract.tenant_id == employee.tenant_id,
            EmploymentContract.is_primary.is_(True),
            EmploymentContract.effective_from <= window_end,
            or_(
                EmploymentContract.effective_to.is_(None),
                EmploymentContract.effective_to >= window_start,
            ),
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def list_rates(db: AsyncSession, tax_year: int | None = None) -> list[StatutoryPaymentRateReference]:
    query = select(StatutoryPaymentRateReference).order_by(
        StatutoryPaymentRateReference.tax_year,
        StatutoryPaymentRateReference.payment_type,
        StatutoryPaymentRateReference.effective_from,
    )
    if tax_year is not None:
        query = query.where(StatutoryPaymentRateReference.tax_year == tax_year)
    result = await db.execute(query)
    return list(result.scalars().all())


async def rate_for(
    db: AsyncSession,
    tax_year: int,
    payment_type: str,
    as_of_date: date | None = None,
) -> StatutoryPaymentRateReference:
    query = select(StatutoryPaymentRateReference).where(
        StatutoryPaymentRateReference.tax_year == tax_year,
        StatutoryPaymentRateReference.payment_type == payment_type,
    )
    if as_of_date is not None:
        query = query.where(
            StatutoryPaymentRateReference.effective_from <= as_of_date,
            StatutoryPaymentRateReference.effective_to >= as_of_date,
        )
    query = query.order_by(StatutoryPaymentRateReference.effective_from.desc()).limit(1)
    result = await db.execute(query)
    rate = result.scalar_one_or_none()
    if (
        rate is None
        and payment_type == "SSP"
        and as_of_date is not None
        and as_of_date < SSP_RULE_CHANGE_DATE
    ):
        # Transitional SSP absences can begin before the 2026/27 rate's
        # effective date, but the claim must continue into that tax year.
        transitional_query = (
            select(StatutoryPaymentRateReference)
            .where(
                StatutoryPaymentRateReference.tax_year == tax_year,
                StatutoryPaymentRateReference.payment_type == payment_type,
            )
            .order_by(StatutoryPaymentRateReference.effective_from.desc())
            .limit(1)
        )
        transitional_result = await db.execute(transitional_query)
        rate = transitional_result.scalar_one_or_none()
    if rate is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"No statutory payment rate is configured for {payment_type} in tax year {tax_year}",
        )
    return rate


async def recovery_policy(
    db: AsyncSession,
    tenant_id: UUID,
    rate: StatutoryPaymentRateReference,
) -> tuple[Decimal, Decimal, bool]:
    """Resolve the tenant's statutory payment recovery policy.

    Standard employers recover 92% of SMP/SPP. Employers claiming Small
    Employers' Relief recover 100% plus the applicable compensation rate. SSP
    is never recoverable.
    """
    if rate.payment_type not in {"SMP", "SPP"}:
        return Decimal("0.00"), Decimal("0.00"), False
    tenant = await db.get(Tenant, tenant_id)
    relief_claimed = bool(tenant and tenant.small_employer_relief_claimed)
    if relief_claimed:
        return Decimal("1.00"), rate.compensation_percentage, True
    return rate.recovery_percentage, Decimal("0.00"), False


async def evaluate_claim(
    db: AsyncSession,
    claim: StatutoryPaymentClaim,
) -> tuple[bool, str, dict[str, Any]]:
    employee = await db.get(Employee, claim.employee_id)
    if employee is None or employee.tenant_id != claim.tenant_id:
        return False, "Employee is not available in this tenant", {}
    rate = await rate_for(db, claim.tax_year, claim.payment_type, claim.claim_start_date)
    evidence: dict[str, Any] = {
        "rule_version": M8_RULE_VERSION,
        "payment_type": claim.payment_type,
        "tax_year": rate.tax_year,
    }
    tax_year_start = _tax_year_start(claim.tax_year, claim.payment_type)
    tax_year_end = date(claim.tax_year + 1, 4, 5)
    transition_ssp = (
        claim.payment_type == "SSP"
        and claim.claim_start_date < tax_year_start
        and claim.claim_start_date >= tax_year_start - timedelta(weeks=28)
        and (claim.claim_end_date is None or claim.claim_end_date >= tax_year_start)
    )
    if not transition_ssp and not tax_year_start <= claim.claim_start_date <= tax_year_end:
        return False, "Claim start date is outside the selected tax year", evidence
    if claim.claim_end_date and claim.claim_end_date > tax_year_end:
        return False, "Claim end date is outside the selected tax year", evidence

    if claim.payment_type == "SSP":
        if claim.claim_start_date < employee.employment_start_date:
            return False, "SSP cannot start before employment", evidence
        if not await _contract_covers_date(db, employee, claim.claim_start_date):
            return False, "SSP cannot start after employment ended", evidence
        if claim.claim_end_date and claim.claim_end_date < claim.claim_start_date:
            return False, "SSP claim end date is before its start date", evidence
        episodes = await _absence_episodes_for_claim(db, claim.id)
        if not episodes:
            return False, "SSP requires a sickness absence episode", evidence
        episode_weekdays = sorted(
            {
                weekday
                for episode in episodes
                for weekday in (episode.qualifying_weekdays or claim.qualifying_weekdays)
            }
        )
        evidence.update(
            {
                "absence_start": min(episode.first_sick_date for episode in episodes).isoformat(),
                "absence_end": max(
                    (episode.last_sick_date or episode.first_sick_date) for episode in episodes
                ).isoformat(),
                "absence_episode_count": len(episodes),
                "qualifying_weekdays": episode_weekdays,
                "waiting_days": 0 if claim.claim_start_date >= SSP_RULE_CHANGE_DATE else 3,
                "lower_earnings_limit_required": False,
                "maximum_weeks": rate.max_weeks,
                "transitional_absence": transition_ssp,
                "started_before_2026_04_06": claim.claim_start_date < SSP_RULE_CHANGE_DATE,
            }
        )
        awe = await _average_weekly_earnings(db, employee, claim.claim_start_date - timedelta(days=1))
        evidence["awe"] = str(awe)
        return True, "SSP claim meets the 2026/27 service and absence checks", evidence

    if claim.payment_type == "SMP":
        if claim.due_date is None:
            return False, "SMP requires an expected week of childbirth", evidence
        qualifying_week, qualifying_week_end = _qualifying_week(claim.due_date)
        claim.qualifying_week = qualifying_week
        if not await _contract_covers_window(
            db, employee, qualifying_week, qualifying_week_end
        ):
            return False, "SMP requires employment during the qualifying week", evidence
        service_weeks = _service_weeks(employee.employment_start_date, qualifying_week_end)
        awe = await _average_weekly_earnings(db, employee, qualifying_week_end)
        evidence.update(
            {
                "qualifying_week": qualifying_week.isoformat(),
                "qualifying_week_end": qualifying_week_end.isoformat(),
                "continuous_service_weeks": service_weeks,
                "average_weekly_earnings": str(awe),
                "earnings_threshold": str(rate.earnings_threshold),
                "required_service_weeks": 26,
            }
        )
        if service_weeks < 26:
            return False, "SMP requires 26 weeks of continuous employment into the qualifying week", evidence
        if awe < rate.earnings_threshold:
            return False, "SMP average weekly earnings are below the statutory threshold", evidence
        return True, "SMP claim meets service and average earnings checks", evidence

    if claim.event_date is None:
        return False, "SPP requires the birth, adoption or surrogacy event date", evidence
    if claim.due_date is None:
        return False, "SPP requires the expected week of childbirth", evidence
    payment_start = claim.intended_start_date or claim.claim_start_date
    if payment_start < claim.event_date:
        return False, "SPP payment cannot start before the event date", evidence
    if not await _contract_covers_date(db, employee, claim.event_date):
        return False, "SPP requires employment through the event date", evidence
    qualifying_week, qualifying_week_end = _qualifying_week(claim.due_date)
    claim.qualifying_week = qualifying_week
    if not await _contract_covers_window(db, employee, qualifying_week, qualifying_week_end):
        return False, "SPP requires employment during the qualifying week", evidence
    service_weeks = _service_weeks(employee.employment_start_date, qualifying_week_end)
    awe = await _average_weekly_earnings(db, employee, qualifying_week_end)
    evidence.update(
        {
            "qualifying_week": qualifying_week.isoformat(),
            "qualifying_week_end": qualifying_week_end.isoformat(),
            "continuous_service_weeks": service_weeks,
            "average_weekly_earnings": str(awe),
            "earnings_threshold": str(rate.earnings_threshold),
            "required_service_weeks": 26,
            "relationship_type": claim.relationship_type,
        }
    )
    if service_weeks < 26:
        return False, "SPP requires 26 weeks of continuous employment into the qualifying week", evidence
    if claim.relationship_type not in SPP_RELATIONSHIPS:
        return False, "SPP requires a qualifying relationship or adopter status", evidence
    if awe < rate.earnings_threshold:
        return False, "SPP average weekly earnings are below the statutory threshold", evidence
    return True, "SPP claim meets service and event checks", evidence


async def calculate_claim_for_period(
    db: AsyncSession,
    claim: StatutoryPaymentClaim,
    period_start: date,
    period_end: date,
) -> StatutoryCalculation | None:
    eligible, reason, evidence = await evaluate_claim(db, claim)
    if not eligible:
        return None
    rate = await rate_for(
        db,
        claim.tax_year,
        claim.payment_type,
        max(period_start, claim.intended_start_date or claim.claim_start_date),
    )
    recovery_percentage, compensation_percentage, relief_claimed = await recovery_policy(
        db, claim.tenant_id, rate
    )
    evidence.update(
        {
            "small_employer_relief_claimed": relief_claimed,
            "recovery_percentage": str(recovery_percentage),
            "compensation_percentage": str(compensation_percentage),
        }
    )
    start = claim.intended_start_date or claim.claim_start_date
    maximum_end = start + timedelta(weeks=rate.max_weeks) - timedelta(days=1)
    end = min(claim.claim_end_date or maximum_end, maximum_end)
    overlap_start = max(start, period_start)
    overlap_end = min(end, period_end)
    if overlap_end < overlap_start:
        return None

    if claim.payment_type == "SSP":
        episodes = await _absence_episodes_for_claim(db, claim.id)
        if not episodes:
            return None
        ordered_qualifying_dates, qualifying_weekdays = _ssp_qualifying_dates(
            claim,
            episodes,
            start,
            start,
            overlap_end,
        )
        prior_days = await _allocated_days(db, claim.id)
        waiting_days = 0 if start >= SSP_RULE_CHANGE_DATE else 3
        payable_dates = [
            item for item in ordered_qualifying_dates[waiting_days:] if item >= overlap_start
        ]
        remaining_days = max(0, rate.max_weeks * max(1, len(qualifying_weekdays)) - prior_days)
        payable_dates = payable_dates[:remaining_days]
        if not payable_dates:
            return None
        awe = await _average_weekly_earnings(
            db, await db.get(Employee, claim.employee_id), start - timedelta(days=1)
        )
        weekly_rate = min(rate.standard_weekly_rate, money(awe * rate.earnings_percentage))
        days_per_week = max(1, len(qualifying_weekdays))
        daily_rate = weekly_rate / Decimal(str(days_per_week))
        amount = money(daily_rate * Decimal(str(len(payable_dates))))
        evidence.update(
            {
                "qualifying_dates": [item.isoformat() for item in payable_dates],
                "prior_allocated_days": prior_days,
                "remaining_days": remaining_days,
                "awe": str(awe),
                "weekly_cap": str(rate.standard_weekly_rate),
                "qualifying_weekdays": sorted(qualifying_weekdays),
            }
        )
        return _calculation(
            amount,
            len(payable_dates),
            Decimal(days_per_week),
            weekly_rate,
            daily_rate,
            evidence,
            recovery_percentage,
            compensation_percentage,
        )

    awe = Decimal(str(evidence["average_weekly_earnings"]))
    days_from_start = (overlap_start - start).days
    if claim.payment_type == "SMP":
        first_end = min(overlap_end, start + timedelta(days=41))
        second_start = max(overlap_start, start + timedelta(days=42))
        first_days = (first_end - overlap_start).days + 1 if first_end >= overlap_start else 0
        second_days = (overlap_end - second_start).days + 1 if overlap_end >= second_start else 0
        first_weekly_rate = money(awe * rate.earnings_percentage)
        second_weekly_rate = min(
            rate.standard_weekly_rate,
            money(awe * rate.earnings_percentage),
        )
        amount = Decimal("0.00")
        segments: list[dict[str, Any]] = []
        if first_days:
            amount += money(first_weekly_rate / Decimal("7") * Decimal(first_days))
            segments.append(
                {
                    "period_start": overlap_start.isoformat(),
                    "period_end": first_end.isoformat(),
                    "days": first_days,
                    "weekly_rate": str(first_weekly_rate),
                    "basis": "90% AWE",
                }
            )
        if second_days:
            amount += money(second_weekly_rate / Decimal("7") * Decimal(second_days))
            segments.append(
                {
                    "period_start": second_start.isoformat(),
                    "period_end": overlap_end.isoformat(),
                    "days": second_days,
                    "weekly_rate": str(second_weekly_rate),
                    "basis": "lower of flat rate and 90% AWE",
                }
            )
        payable_days = first_days + second_days
        weighted_weekly_rate = money(amount / Decimal(payable_days) * Decimal("7"))
        daily_rate = amount / Decimal(payable_days)
        evidence.update(
            {
                "average_weekly_earnings": str(awe),
                "days_from_start": days_from_start,
                "payable_days": payable_days,
                "rate_segments": segments,
                "weekly_rate_basis": "Segmented SMP rates at the six-week boundary",
            }
        )
        return _calculation(
            amount,
            payable_days,
            Decimal("7"),
            weighted_weekly_rate,
            daily_rate,
            evidence,
            recovery_percentage,
            compensation_percentage,
        )
    else:
        max_days = claim.requested_weeks * 7
        if days_from_start >= max_days:
            return None
        overlap_end = min(overlap_end, start + timedelta(days=max_days - 1))
        weekly_rate = min(rate.standard_weekly_rate, money(awe * rate.earnings_percentage))

    payable_days = (overlap_end - overlap_start).days + 1
    daily_rate = weekly_rate / Decimal("7")
    amount = money(daily_rate * Decimal(str(payable_days)))
    evidence.update(
        {
            "average_weekly_earnings": str(awe),
            "days_from_start": days_from_start,
            "payable_days": payable_days,
            "weekly_rate_basis": "90% AWE for SMP first six weeks; lower of flat rate and 90% AWE thereafter"
            if claim.payment_type == "SMP"
            else "lower of flat rate and 90% AWE",
        }
    )
    return _calculation(
        amount,
        payable_days,
        Decimal("7"),
        weekly_rate,
        daily_rate,
        evidence,
        recovery_percentage,
        compensation_percentage,
    )


async def calculate_statutory_allocations(
    db: AsyncSession,
    tenant_id: UUID,
    employee_ids: set[UUID],
    period: PayRunCreate,
    pay_run_id: UUID,
) -> dict[UUID, list[StatutoryPaymentAllocation]]:
    result = await db.execute(
        select(StatutoryPaymentClaim).where(
            StatutoryPaymentClaim.tenant_id == tenant_id,
            StatutoryPaymentClaim.employee_id.in_(employee_ids),
            StatutoryPaymentClaim.status == "approved",
            StatutoryPaymentClaim.tax_year == period.tax_year,
            StatutoryPaymentClaim.claim_start_date <= period.period_end,
        )
    )
    allocations_by_employee: dict[UUID, list[StatutoryPaymentAllocation]] = {}
    for claim in result.scalars().all():
        if claim.claim_end_date and claim.claim_end_date < period.period_start:
            continue
        existing_result = await db.execute(
            select(StatutoryPaymentAllocation).where(
                StatutoryPaymentAllocation.claim_id == claim.id,
                StatutoryPaymentAllocation.pay_run_id == pay_run_id,
                StatutoryPaymentAllocation.payment_period_start == period.period_start,
            )
        )
        existing = existing_result.scalar_one_or_none()
        if existing is not None:
            allocations_by_employee.setdefault(claim.employee_id, []).append(existing)
            continue
        calculation = await calculate_claim_for_period(
            db, claim, period.period_start, period.period_end
        )
        if calculation is None or calculation.amount <= 0:
            continue
        calculation.evidence.update(
            {
                "replaces_contract_pay": claim.replaces_contract_pay,
            }
        )
        calculation.evidence.setdefault("qualifying_weekdays", claim.qualifying_weekdays)
        allocation = StatutoryPaymentAllocation(
            tenant_id=tenant_id,
            claim_id=claim.id,
            employee_id=claim.employee_id,
            pay_run_id=pay_run_id,
            payment_type=claim.payment_type,
            payment_period_start=period.period_start,
            payment_period_end=period.period_end,
            eligible_days=calculation.eligible_days,
            weeks_paid=calculation.weeks_paid,
            weekly_rate=calculation.weekly_rate,
            daily_rate=calculation.daily_rate,
            amount=calculation.amount,
            recoverable_amount=calculation.recoverable_amount,
            compensation_amount=calculation.compensation_amount,
            status="allocated",
            rule_version=M8_RULE_VERSION,
            calculation_evidence=calculation.evidence,
            calculation_hash=_hash_calculation(claim, period, calculation),
        )
        db.add(allocation)
        allocations_by_employee.setdefault(claim.employee_id, []).append(allocation)
    await db.flush()
    return allocations_by_employee


async def schedule_for_claim(
    db: AsyncSession,
    claim: StatutoryPaymentClaim,
) -> list[dict[str, Any]]:
    eligible, reason, evidence = await evaluate_claim(db, claim)
    if not eligible:
        return []
    start = claim.intended_start_date or claim.claim_start_date
    rate = await rate_for(db, claim.tax_year, claim.payment_type, start)
    recovery_percentage, compensation_percentage, relief_claimed = await recovery_policy(
        db, claim.tenant_id, rate
    )
    weeks = rate.max_weeks if claim.payment_type == "SMP" else claim.requested_weeks
    maximum_end = start + timedelta(weeks=weeks) - timedelta(days=1)
    end = min(claim.claim_end_date or maximum_end, maximum_end)
    if end < start:
        return []

    if claim.payment_type == "SSP":
        episodes = await _absence_episodes_for_claim(db, claim.id)
        qualifying_dates, qualifying_weekdays = _ssp_qualifying_dates(
            claim,
            episodes,
            start,
            start,
            end,
        )
        waiting_days = 0 if start >= SSP_RULE_CHANGE_DATE else 3
        payable_dates = qualifying_dates[waiting_days:]
        payable_dates = payable_dates[: rate.max_weeks * max(1, len(qualifying_weekdays))]
        if not payable_dates:
            return []
        awe = Decimal(str(evidence.get("awe", "0.00")))
        weekly_rate = min(rate.standard_weekly_rate, money(awe * rate.earnings_percentage))
        daily_rate = weekly_rate / Decimal(str(max(1, len(qualifying_weekdays))))
        rows: list[dict[str, Any]] = []
        grouped_dates: dict[int, list[date]] = {}
        for item in payable_dates:
            week_number = ((item - start).days // 7) + 1
            grouped_dates.setdefault(week_number, []).append(item)
        for week_number, dates in grouped_dates.items():
            amount = money(daily_rate * Decimal(len(dates)))
            rows.append(
                {
                    "week_number": week_number,
                    "period_start": min(dates).isoformat(),
                    "period_end": max(dates).isoformat(),
                    "weekly_rate": str(amount),
                    "full_weekly_rate": str(money(weekly_rate)),
                    "eligible_days": len(dates),
                    "payment_type": claim.payment_type,
                    "reason": reason,
                    "recovery_percentage": str(recovery_percentage),
                    "compensation_percentage": str(compensation_percentage),
                    "small_employer_relief_claimed": relief_claimed,
                }
            )
        return rows

    awe = Decimal(str(evidence["average_weekly_earnings"]))
    earnings_related_rate = money(awe * rate.earnings_percentage)
    weeks = ((end - start).days + 1 + 6) // 7
    payment_rows: list[dict[str, Any]] = []
    for index in range(weeks):
        week_start = start + timedelta(weeks=index)
        week_end = min(week_start + timedelta(days=6), end)
        week_days = (week_end - week_start).days + 1
        if claim.payment_type == "SMP" and index < 6:
            weekly = earnings_related_rate
        else:
            weekly = min(rate.standard_weekly_rate, earnings_related_rate)
        payment_rows.append(
            {
                "week_number": index + 1,
                "period_start": week_start.isoformat(),
                "period_end": week_end.isoformat(),
                "weekly_rate": str(money(weekly * Decimal(week_days) / Decimal("7"))),
                "full_weekly_rate": str(money(weekly)),
                "eligible_days": week_days,
                "payment_type": claim.payment_type,
                "reason": reason,
                "recovery_percentage": str(recovery_percentage),
                "compensation_percentage": str(compensation_percentage),
                "small_employer_relief_claimed": relief_claimed,
            }
        )
    return payment_rows


def _ssp_qualifying_dates(
    claim: StatutoryPaymentClaim,
    episodes: list[SicknessAbsenceEpisode],
    start: date,
    period_start: date,
    period_end: date,
) -> tuple[list[date], set[int]]:
    """Return distinct qualifying sick dates and their weekday pattern."""
    qualifying_dates: set[date] = set()
    qualifying_weekdays: set[int] = set()
    for episode in episodes:
        absence_start = max(episode.first_sick_date, start, period_start)
        absence_end = min(episode.last_sick_date or period_end, period_end)
        if absence_end < absence_start:
            continue
        weekdays = episode.qualifying_weekdays or claim.qualifying_weekdays or [0, 1, 2, 3, 4]
        qualifying_weekdays.update(weekdays)
        qualifying_dates.update(
            absence_start + timedelta(days=offset)
            for offset in range((absence_end - absence_start).days + 1)
            if (absence_start + timedelta(days=offset)).weekday() in weekdays
        )
    return sorted(qualifying_dates), qualifying_weekdays


async def eps_recoveries_for_period(
    db: AsyncSession,
    tenant_id: UUID,
    tax_year: int,
    period_end: date,
) -> dict[str, Decimal]:
    """Return YTD SMP/SPP recovery values for automatic EPS drafting."""
    tax_year_start = date(tax_year, 4, 6)
    result = await db.execute(
        select(
            StatutoryPaymentAllocation.payment_type,
            func.coalesce(func.sum(StatutoryPaymentAllocation.recoverable_amount), 0),
            func.coalesce(func.sum(StatutoryPaymentAllocation.compensation_amount), 0),
        ).where(
            StatutoryPaymentAllocation.tenant_id == tenant_id,
            StatutoryPaymentAllocation.payment_period_end >= tax_year_start,
            StatutoryPaymentAllocation.payment_period_end <= period_end,
            StatutoryPaymentAllocation.status == "allocated",
            StatutoryPaymentAllocation.payment_type.in_(["SMP", "SPP"]),
        ).group_by(StatutoryPaymentAllocation.payment_type)
    )
    values = {
        "smp_recovered_ytd": Decimal("0.00"),
        "smp_compensation_ytd": Decimal("0.00"),
        "spp_recovered_ytd": Decimal("0.00"),
        "spp_compensation_ytd": Decimal("0.00"),
    }
    for payment_type, recovered, compensation in result.all():
        prefix = payment_type.lower()
        values[f"{prefix}_recovered_ytd"] = money(recovered or Decimal("0.00"))
        values[f"{prefix}_compensation_ytd"] = money(compensation or Decimal("0.00"))
    return values


async def _absence_for_claim(db: AsyncSession, claim_id: UUID) -> SicknessAbsenceEpisode | None:
    episodes = await _absence_episodes_for_claim(db, claim_id)
    return episodes[0] if episodes else None


async def _absence_episodes_for_claim(
    db: AsyncSession,
    claim_id: UUID,
) -> list[SicknessAbsenceEpisode]:
    result = await db.execute(
        select(SicknessAbsenceEpisode)
        .where(SicknessAbsenceEpisode.claim_id == claim_id)
        .order_by(SicknessAbsenceEpisode.first_sick_date)
    )
    return list(result.scalars().all())


async def _allocated_days(db: AsyncSession, claim_id: UUID) -> int:
    result = await db.execute(
        select(func.coalesce(func.sum(StatutoryPaymentAllocation.eligible_days), 0)).where(
            StatutoryPaymentAllocation.claim_id == claim_id,
            StatutoryPaymentAllocation.status == "allocated",
        )
    )
    return int(result.scalar_one() or 0)


async def _average_weekly_earnings(
    db: AsyncSession,
    employee: Employee | None,
    reference_date: date,
) -> Decimal:
    if employee is None:
        return Decimal("0.00")
    contract_result = await db.execute(
        select(EmploymentContract)
        .where(
            EmploymentContract.employee_id == employee.id,
            EmploymentContract.tenant_id == employee.tenant_id,
            EmploymentContract.is_primary.is_(True),
            EmploymentContract.effective_from <= reference_date,
            or_(
                EmploymentContract.effective_to.is_(None),
                EmploymentContract.effective_to >= reference_date,
            ),
        )
        .order_by(EmploymentContract.effective_from.desc())
        .limit(1)
    )
    contract = contract_result.scalar_one_or_none()
    result = await db.execute(
        select(PayrollRunLine, PayPeriod)
        .join(PayrollRun, PayrollRun.id == PayrollRunLine.pay_run_id)
        .join(PayPeriod, PayPeriod.id == PayrollRun.pay_period_id)
        .where(
            PayrollRunLine.tenant_id == employee.tenant_id,
            PayrollRunLine.employee_id == employee.id,
            PayrollRun.status == "calculated",
            PayPeriod.payment_date <= reference_date,
        )
        .order_by(PayPeriod.payment_date.desc())
    )
    rows = list(result.all())
    if rows:
        end_payday = rows[0][1].payment_date
        eight_weeks_before = end_payday - timedelta(days=56)
        anchor_dates = [
            period.payment_date
            for _row, period in rows
            if period.payment_date <= eight_weeks_before
        ]
        anchor_payday = max(anchor_dates) if anchor_dates else None
        relevant_rows = [
            (row, period)
            for row, period in rows
            if anchor_payday is None or period.payment_date > anchor_payday
        ]
        if relevant_rows:
            total = sum((row.niable_pay for row, _period in relevant_rows), Decimal("0.00"))
            frequency = contract.pay_frequency if contract else "irregular"
            if frequency == "monthly":
                periods = len(
                    {(period.payment_date.year, period.payment_date.month) for _row, period in relevant_rows}
                )
                return money(total / Decimal(str(max(1, periods))) * Decimal("12") / Decimal("52"))
            if frequency in {"weekly", "fortnightly", "four_weekly"}:
                weeks_per_payment = {"weekly": 1, "fortnightly": 2, "four_weekly": 4}[frequency]
                return money(total / Decimal(str(len(relevant_rows) * weeks_per_payment)))
            first_payday = min(period.payment_date for _row, period in relevant_rows)
            covered_days = max(1, (end_payday - first_payday).days + 1)
            return money(total / Decimal(str(covered_days)) * Decimal("7"))
    return money((contract.annual_salary or Decimal("0.00")) / Decimal("52")) if contract else Decimal("0.00")


def _service_weeks(start: date, end: date) -> int:
    if end < start:
        return 0
    return ((end - start).days + 1) // 7


def _calculation(
    amount: Decimal,
    eligible_days: int,
    days_per_week: Decimal,
    weekly_rate: Decimal,
    daily_rate: Decimal,
    evidence: dict[str, Any],
    recovery_percentage: Decimal,
    compensation_percentage: Decimal,
) -> StatutoryCalculation:
    amount = money(amount)
    return StatutoryCalculation(
        amount=amount,
        recoverable_amount=money(amount * recovery_percentage),
        compensation_amount=money(amount * compensation_percentage),
        eligible_days=eligible_days,
        weeks_paid=(Decimal(eligible_days) / days_per_week).quantize(Decimal("0.0001")),
        weekly_rate=money(weekly_rate),
        daily_rate=daily_rate.quantize(Decimal("0.0001")),
        evidence=evidence,
    )


def _hash_calculation(
    claim: StatutoryPaymentClaim,
    period: PayRunCreate,
    calculation: StatutoryCalculation,
) -> str:
    payload = {
        "claim_id": str(claim.id),
        "payment_type": claim.payment_type,
        "period_start": period.period_start.isoformat(),
        "period_end": period.period_end.isoformat(),
        "amount": str(calculation.amount),
        "evidence": calculation.evidence,
    }
    return sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def default_rate_rows() -> tuple[dict[str, Any], ...]:
    """Return copied seed rows for local bootstrap and migration tests."""
    return tuple(dict(row, rule_version=M8_RULE_VERSION) for row in RATE_ROWS)
