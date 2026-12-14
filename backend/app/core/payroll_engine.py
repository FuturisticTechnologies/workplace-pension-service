"""Milestone 5 payroll calculation engine with PAYE and National Insurance."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import TypedDict, cast
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import desc, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ni import (
    NationalInsuranceReference,
    calculate_national_insurance,
    default_ni_reference,
)
from app.core.paye import (
    PayeReference,
    TaxBasis,
    calculate_paye,
    default_paye_reference,
    infer_tax_basis,
    money,
)
from app.core.payroll_framework import PAY_FREQUENCIES
from app.core.pension import calculate_and_persist_pension
from app.core.statutory_payments import calculate_statutory_allocations
from app.models.employee import Employee
from app.models.employment import EmploymentContract
from app.models.ni import NationalInsuranceTaxYearReference
from app.models.paye import PayeTaxYearReference, TaxCodeHistory
from app.models.payroll import (
    PayPeriod,
    PayrollLedgerEntry,
    PayrollLineItem,
    PayrollRun,
    PayrollRunLine,
)
from app.models.pension import PensionContribution, PensionRefund
from app.models.statutory_payments import StatutoryPaymentAllocation
from app.schemas.payroll import PayrollAdjustmentCreate, PayRunCreate

CALCULATION_VERSION = "m5-ni-v1"


class _TaxState(TypedDict):
    tax_code: str
    tax_basis: TaxBasis


def _money(value: Decimal) -> Decimal:
    return money(value)


def _statutory_contract_pay_offset(
    payload: PayRunCreate,
    statutory_allocations: list[StatutoryPaymentAllocation],
    base_salary: Decimal,
) -> Decimal:
    """Reduce contractual pay for approved statutory leave allocations.

    Statutory pay replaces the corresponding contractual pay days by default.
    The offset is capped at the period's base salary so overlapping claims
    cannot make the payroll line negative.
    """
    period_days = max(1, (payload.period_end - payload.period_start).days + 1)
    offset = Decimal("0.00")
    for allocation in statutory_allocations:
        evidence = allocation.calculation_evidence or {}
        if not evidence.get("replaces_contract_pay", True):
            continue
        if allocation.payment_type == "SSP":
            weekdays = evidence.get("qualifying_weekdays", [0, 1, 2, 3, 4])
            denominator = sum(
                1
                for day_offset in range(period_days)
                if (payload.period_start + timedelta(days=day_offset)).weekday() in weekdays
            )
        else:
            denominator = period_days
        if denominator:
            offset += base_salary * Decimal(allocation.eligible_days) / Decimal(denominator)
    return _money(min(base_salary, max(Decimal("0.00"), offset)))


def _periods_per_year(pay_frequency: str) -> Decimal:
    for frequency in PAY_FREQUENCIES:
        if frequency["code"] == pay_frequency:
            return Decimal(str(frequency["periods_per_tax_year"]))
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Unsupported pay frequency",
    )


async def calculate_and_persist_pay_run(
    db: AsyncSession,
    tenant_id: UUID,
    payload: PayRunCreate,
    *,
    created_by_user_id: UUID | None,
) -> PayrollRun:
    period = await _get_or_create_pay_period(db, tenant_id, payload)
    existing_run = await db.execute(
        select(PayrollRun.id).where(
            PayrollRun.tenant_id == tenant_id,
            PayrollRun.pay_period_id == period.id,
        )
    )
    if existing_run.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payroll run already exists for this pay period",
        )

    eligible_rows = await _eligible_employee_contracts(db, tenant_id, payload)
    if not eligible_rows:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No active employees with matching primary contracts for this pay period",
        )

    adjustments = _adjustments_by_employee(payload.adjustments)
    _ensure_adjustments_match_eligible_employees(adjustments, eligible_rows)

    now = datetime.now(UTC)
    pay_run = PayrollRun(
        tenant_id=tenant_id,
        pay_period_id=period.id,
        status="calculated",
        employee_count=0,
        gross_earnings=Decimal("0.00"),
        total_deductions=Decimal("0.00"),
        net_pay=Decimal("0.00"),
        currency="GBP",
        calculation_version=CALCULATION_VERSION,
        calculated_at=now,
        created_by_user_id=created_by_user_id,
    )
    db.add(pay_run)
    await db.flush()

    lines: list[PayrollRunLine] = []
    line_items: list[PayrollLineItem] = []
    statutory_allocations = await calculate_statutory_allocations(
        db,
        tenant_id,
        {employee.id for employee, _contract in eligible_rows},
        payload,
        pay_run.id,
    )
    if statutory_allocations:
        pay_run.calculation_version = "m8-statutory-v1"
    periods = _periods_per_year(payload.pay_frequency)
    paye_reference = await _paye_reference(db, payload.tax_year)
    ni_reference = await _ni_reference(db, payload.tax_year)

    refund_result = await db.execute(
        select(PensionRefund).where(
            PensionRefund.tenant_id == tenant_id,
            PensionRefund.status == "pending",
            PensionRefund.employee_id.in_({employee.id for employee, _contract in eligible_rows}),
        )
    )
    refunds: dict[UUID, list[PensionRefund]] = defaultdict(list)
    for refund in refund_result.scalars().all():
        refunds[refund.employee_id].append(refund)

    total_gross = Decimal("0.00")
    total_paye_tax = Decimal("0.00")
    total_employee_ni = Decimal("0.00")
    total_employer_ni = Decimal("0.00")
    total_employee_pension = Decimal("0.00")
    total_employer_pension = Decimal("0.00")
    total_deductions = Decimal("0.00")
    total_net = Decimal("0.00")
    for employee, contract in eligible_rows:
        employee_adjustments = adjustments.get(employee.id, [])
        line, items = await _calculate_employee_line(
            db,
            pay_run.id,
            tenant_id,
            payload,
            period,
            employee,
            contract,
            periods,
            employee_adjustments,
            paye_reference,
            ni_reference,
            statutory_allocations.get(employee.id, []),
            created_by_user_id,
            refunds.get(employee.id, []),
        )
        db.add(line)
        await db.flush()
        for refund in refunds.get(employee.id, []):
            refund.status = "applied"
            refund.pay_run_id = pay_run.id
            refund.pay_run_line_id = line.id
            refund.evidence = {**refund.evidence, "pay_run_id": str(pay_run.id), "pay_run_line_id": str(line.id)}
            contribution_ids = [UUID(i) for i in refund.evidence.get("contribution_ids", [])]
            if contribution_ids:
                applied = await db.execute(select(PensionContribution).where(PensionContribution.id.in_(contribution_ids)))
                for contribution in applied.scalars().all():
                    contribution.status = "refunded"
        if line.pension_scheme_id is not None:
            contribution_result = await db.execute(
                select(PensionContribution).where(
                    PensionContribution.pay_run_id == pay_run.id,
                    PensionContribution.employee_id == employee.id,
                    PensionContribution.scheme_id == line.pension_scheme_id,
                )
            )
            contribution = contribution_result.scalar_one_or_none()
            if contribution is not None:
                contribution.pay_run_line_id = line.id
        for allocation in statutory_allocations.get(employee.id, []):
            allocation.pay_run_line_id = line.id
        for item in items:
            item.pay_run_line_id = line.id
            db.add(item)
        lines.append(line)
        line_items.extend(items)
        total_gross += line.gross_pay
        total_paye_tax += line.paye_tax
        total_employee_ni += line.employee_ni
        total_employer_ni += line.employer_ni
        total_employee_pension += line.employee_pension
        total_employer_pension += line.employer_pension
        total_deductions += line.total_deductions
        total_net += line.net_pay

    pay_run.employee_count = len(lines)
    pay_run.gross_earnings = _money(total_gross)
    pay_run.total_paye_tax = _money(total_paye_tax)
    pay_run.total_employee_ni = _money(total_employee_ni)
    pay_run.total_employer_ni = _money(total_employer_ni)
    pay_run.total_employee_pension = _money(total_employee_pension)
    pay_run.total_employer_pension = _money(total_employer_pension)
    pay_run.total_deductions = _money(total_deductions)
    pay_run.net_pay = _money(total_net)
    pay_run.employer_payroll_cost = _money(total_gross + total_employer_ni + total_employer_pension)
    if total_employee_pension > 0 or total_employer_pension > 0:
        pay_run.calculation_version = "m9-pension-v1"
    await db.flush()

    ledger_entry = await _append_ledger_entry(
        db,
        tenant_id,
        pay_run,
        period,
        lines,
        line_items,
        statutory_allocations=statutory_allocations,
        pension_refunds=[r for items_ in refunds.values() for r in items_],
        created_by_user_id=created_by_user_id,
        created_at=now,
    )
    pay_run.ledger_entry_hash = ledger_entry.entry_hash
    await db.flush()
    await db.refresh(pay_run)
    return pay_run


async def _get_or_create_pay_period(
    db: AsyncSession,
    tenant_id: UUID,
    payload: PayRunCreate,
) -> PayPeriod:
    result = await db.execute(
        select(PayPeriod).where(
            PayPeriod.tenant_id == tenant_id,
            PayPeriod.tax_year == payload.tax_year,
            PayPeriod.pay_frequency == payload.pay_frequency,
            PayPeriod.period_number == payload.period_number,
        )
    )
    period = result.scalar_one_or_none()
    if period is not None:
        if (
            period.period_start != payload.period_start
            or period.period_end != payload.period_end
            or period.payment_date != payload.payment_date
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Existing pay period has different dates",
            )
        return period

    period = PayPeriod(
        tenant_id=tenant_id,
        tax_year=payload.tax_year,
        period_number=payload.period_number,
        pay_frequency=payload.pay_frequency,
        period_start=payload.period_start,
        period_end=payload.period_end,
        payment_date=payload.payment_date,
        status="open",
    )
    db.add(period)
    await db.flush()
    return period


async def _eligible_employee_contracts(
    db: AsyncSession,
    tenant_id: UUID,
    payload: PayRunCreate,
) -> list[tuple[Employee, EmploymentContract]]:
    stmt = (
        select(Employee, EmploymentContract)
        .join(
            EmploymentContract,
            EmploymentContract.employee_id == Employee.id,
        )
        .where(
            Employee.tenant_id == tenant_id,
            Employee.employment_status == "active",
            EmploymentContract.tenant_id == tenant_id,
            EmploymentContract.is_primary.is_(True),
            EmploymentContract.pay_frequency == payload.pay_frequency,
            EmploymentContract.effective_from <= payload.period_end,
            or_(
                EmploymentContract.effective_to.is_(None),
                EmploymentContract.effective_to >= payload.period_start,
            ),
        )
        .order_by(Employee.employee_number)
    )
    if payload.employee_ids is not None:
        stmt = stmt.where(Employee.id.in_(payload.employee_ids))

    result = await db.execute(stmt)
    return list(result.tuples().all())


def _adjustments_by_employee(
    adjustments: list[PayrollAdjustmentCreate],
) -> dict[UUID, list[PayrollAdjustmentCreate]]:
    grouped: dict[UUID, list[PayrollAdjustmentCreate]] = defaultdict(list)
    for adjustment in adjustments:
        grouped[adjustment.employee_id].append(adjustment)
    return grouped


def _ensure_adjustments_match_eligible_employees(
    adjustments: dict[UUID, list[PayrollAdjustmentCreate]],
    eligible_rows: list[tuple[Employee, EmploymentContract]],
) -> None:
    eligible_employee_ids = {employee.id for employee, _contract in eligible_rows}
    unknown_employee_ids = set(adjustments) - eligible_employee_ids
    if unknown_employee_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Adjustments reference employees outside this pay run",
        )


async def _calculate_employee_line(
    db: AsyncSession,
    pay_run_id: UUID,
    tenant_id: UUID,
    payload: PayRunCreate,
    period: PayPeriod,
    employee: Employee,
    contract: EmploymentContract,
    periods_per_year: Decimal,
    adjustments: list[PayrollAdjustmentCreate],
    paye_reference: PayeReference,
    ni_reference: NationalInsuranceReference,
    statutory_allocations: list[StatutoryPaymentAllocation],
    created_by_user_id: UUID | None,
    pension_refunds: list[PensionRefund] | None = None,
) -> tuple[PayrollRunLine, list[PayrollLineItem]]:
    refund_employee = _money(sum((r.employee_amount for r in pension_refunds or []), Decimal("0.00")))
    refund_employer = _money(sum((r.employer_amount for r in pension_refunds or []), Decimal("0.00")))
    annual_salary = contract.annual_salary or Decimal("0.00")
    base_salary = _money(annual_salary / periods_per_year)
    earnings = _money(
        sum(
            (adjustment.amount for adjustment in adjustments if adjustment.item_type == "earning"),
            Decimal("0.00"),
        )
    )
    deductions = _money(
        sum(
            (
                adjustment.amount
                for adjustment in adjustments
                if adjustment.item_type == "deduction"
            ),
            Decimal("0.00"),
        )
    )
    statutory_earnings = _money(
        sum((allocation.amount for allocation in statutory_allocations), Decimal("0.00"))
    )
    statutory_contract_pay_offset = _statutory_contract_pay_offset(
        payload, statutory_allocations, base_salary
    )
    gross = _money(base_salary + earnings + statutory_earnings - statutory_contract_pay_offset + refund_employee)
    pension = await calculate_and_persist_pension(
        db,
        tenant_id,
        employee,
        payload,
        period,
        pay_run_id,
        base_salary,
        adjustments,
        statutory_earnings,
        statutory_contract_pay_offset,
        created_by_user_id=created_by_user_id,
    )
    niable_pay = _money(
        max(
            Decimal("0.00"),
            base_salary
            + sum(
                (
                    adjustment.amount
                    for adjustment in adjustments
                    if adjustment.item_type == "earning" and adjustment.niable
                ),
                Decimal("0.00"),
            )
            + statutory_earnings
            - statutory_contract_pay_offset,
        )
    )
    taxable_pay = _money(
        max(
            Decimal("0.00"),
            base_salary
            + sum(
                (
                    adjustment.amount
                    for adjustment in adjustments
                    if adjustment.item_type == "earning" and adjustment.taxable
                ),
                Decimal("0.00"),
            )
            + statutory_earnings
            - statutory_contract_pay_offset
            + refund_employee
            - sum(
                (
                    adjustment.amount
                    for adjustment in adjustments
                    if adjustment.item_type == "deduction" and adjustment.taxable
                ),
                Decimal("0.00"),
            ),
        )
    )
    tax_state = await _tax_code_for_employee(
        db,
        tenant_id,
        employee,
        payload.payment_date,
    )
    previous_taxable_pay_ytd, previous_paye_tax_ytd = await _previous_paye_ytd(
        db,
        tenant_id,
        employee.id,
        payload,
    )
    paye = calculate_paye(
        gross_pay=gross,
        taxable_pay=taxable_pay,
        tax_code=tax_state["tax_code"],
        tax_basis=tax_state["tax_basis"],
        pay_frequency=payload.pay_frequency,
        period_number=payload.period_number,
        previous_taxable_pay_ytd=previous_taxable_pay_ytd,
        previous_paye_tax_ytd=previous_paye_tax_ytd,
        reference=paye_reference,
    )
    previous_niable_pay_ytd, previous_employee_ni_ytd, previous_employer_ni_ytd = (
        await _previous_ni_ytd(
            db,
            tenant_id,
            employee.id,
            payload,
        )
    )
    national_insurance = calculate_national_insurance(
        niable_pay=niable_pay,
        ni_category=employee.ni_category,
        pay_frequency=payload.pay_frequency,
        period_number=payload.period_number,
        previous_niable_pay_ytd=previous_niable_pay_ytd,
        previous_employee_ni_ytd=previous_employee_ni_ytd,
        previous_employer_ni_ytd=previous_employer_ni_ytd,
        is_director=employee.is_director,
        director_ni_method=employee.director_ni_method,
        reference=ni_reference,
    )
    total_deductions = _money(
        deductions + paye.paye_tax + national_insurance.employee_ni + pension.employee_amount
    )
    net = _money(gross - total_deductions)
    if net < Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Deductions, PAYE and employee NI cannot exceed gross pay",
        )

    line = PayrollRunLine(
        tenant_id=tenant_id,
        pay_run_id=pay_run_id,
        employee_id=employee.id,
        contract_id=contract.id,
        employee_number=employee.employee_number,
        employee_name=f"{employee.first_name} {employee.last_name}",
        base_salary=base_salary,
        additional_earnings=_money(
            earnings + statutory_earnings - statutory_contract_pay_offset + refund_employee
        ),
        gross_pay=gross,
        taxable_pay=paye.taxable_pay,
        paye_tax=paye.paye_tax,
        tax_code=paye.tax_code,
        tax_basis=paye.tax_basis,
        tax_allowance=paye.tax_allowance,
        tax_due_to_date=paye.tax_due_to_date,
        tax_paid_to_date=paye.tax_paid_to_date,
        ni_category=national_insurance.ni_category,
        niable_pay=national_insurance.niable_pay,
        employee_ni=national_insurance.employee_ni,
        employer_ni=national_insurance.employer_ni,
        ni_calculation_basis=national_insurance.calculation_basis,
        ni_primary_threshold=national_insurance.primary_threshold,
        ni_secondary_threshold=national_insurance.secondary_threshold,
        ni_upper_earnings_limit=national_insurance.upper_earnings_limit,
        employee_ni_due_to_date=national_insurance.employee_ni_due_to_date,
        employee_ni_paid_to_date=national_insurance.employee_ni_paid_to_date,
        employer_ni_due_to_date=national_insurance.employer_ni_due_to_date,
        employer_ni_paid_to_date=national_insurance.employer_ni_paid_to_date,
        qualifying_earnings=pension.qualifying_earnings,
        employee_pension=pension.employee_amount,
        employer_pension=_money(pension.employer_amount - refund_employer),
        pension_scheme_id=pension.scheme_id,
        total_deductions=total_deductions,
        net_pay=net,
        currency=contract.currency,
    )
    items = [
        PayrollLineItem(
            tenant_id=tenant_id,
            pay_run_id=pay_run_id,
            pay_run_line_id=pay_run_id,
            employee_id=employee.id,
            item_type="earning",
            code="BASIC",
            description="Base salary",
            amount=base_salary,
            taxable=True,
            pensionable=True,
            niable=True,
            source="contract",
        )
    ]
    for adjustment in adjustments:
        items.append(
            PayrollLineItem(
                tenant_id=tenant_id,
                pay_run_id=pay_run_id,
                pay_run_line_id=pay_run_id,
                employee_id=employee.id,
                item_type=adjustment.item_type,
                code=adjustment.code,
                description=adjustment.description,
                amount=_money(adjustment.amount),
                taxable=adjustment.taxable,
                pensionable=adjustment.pensionable,
                niable=adjustment.niable,
                source="manual",
            )
        )
    for allocation in statutory_allocations:
        items.append(
            PayrollLineItem(
                tenant_id=tenant_id,
                pay_run_id=pay_run_id,
                pay_run_line_id=pay_run_id,
                employee_id=employee.id,
                item_type="earning",
                code=allocation.payment_type,
                description=f"Statutory {allocation.payment_type} payment",
                amount=_money(allocation.amount),
                taxable=True,
                pensionable=False,
                niable=True,
                source="statutory_payment",
                statutory_allocation_id=allocation.id,
            )
        )
    if statutory_contract_pay_offset > 0:
        items.append(
            PayrollLineItem(
                tenant_id=tenant_id,
                pay_run_id=pay_run_id,
                pay_run_line_id=pay_run_id,
                employee_id=employee.id,
                item_type="earning",
                code="STATUTORY_CONTRACT_OFFSET",
                description="Contract pay replaced by statutory leave",
                amount=_money(-statutory_contract_pay_offset),
                taxable=True,
                pensionable=False,
                niable=True,
                source="statutory_payment",
            )
        )
    items.append(
        PayrollLineItem(
            tenant_id=tenant_id,
            pay_run_id=pay_run_id,
            pay_run_line_id=pay_run_id,
            employee_id=employee.id,
            item_type="deduction",
            code="PAYE",
            description="PAYE income tax",
            amount=paye.paye_tax,
            taxable=False,
            pensionable=False,
            niable=False,
            source="paye",
        )
    )
    items.append(
        PayrollLineItem(
            tenant_id=tenant_id,
            pay_run_id=pay_run_id,
            pay_run_line_id=pay_run_id,
            employee_id=employee.id,
            item_type="deduction",
            code="EE_NI",
            description="Employee National Insurance",
            amount=national_insurance.employee_ni,
            taxable=False,
            pensionable=False,
            niable=False,
            source="national_insurance",
        )
    )
    items.append(
        PayrollLineItem(
            tenant_id=tenant_id,
            pay_run_id=pay_run_id,
            pay_run_line_id=pay_run_id,
            employee_id=employee.id,
            item_type="employer_contribution",
            code="ER_NI",
            description="Employer National Insurance",
            amount=national_insurance.employer_ni,
            taxable=False,
            pensionable=False,
            niable=False,
            source="national_insurance",
        )
    )
    for refund in pension_refunds or []:
        items.append(
            PayrollLineItem(
                tenant_id=tenant_id,
                pay_run_id=pay_run_id,
                pay_run_line_id=pay_run_id,
                employee_id=employee.id,
                item_type="earning",
                code="PENSION_REFUND",
                description=f"Pension opt-out refund (membership {refund.membership_id})",
                amount=_money(refund.employee_amount),
                taxable=True,
                pensionable=False,
                niable=False,
                source="pension_refund",
            )
        )
        items.append(
            PayrollLineItem(
                tenant_id=tenant_id,
                pay_run_id=pay_run_id,
                pay_run_line_id=pay_run_id,
                employee_id=employee.id,
                item_type="employer_contribution",
                code="PENSION_ER_REVERSAL",
                description=f"Employer pension reversal (membership {refund.membership_id})",
                amount=_money(-refund.employer_amount),
                taxable=False,
                pensionable=False,
                niable=False,
                source="pension_refund",
            )
        )
    if pension.employee_amount > 0:
        items.append(
            PayrollLineItem(
                tenant_id=tenant_id,
                pay_run_id=pay_run_id,
                pay_run_line_id=pay_run_id,
                employee_id=employee.id,
                item_type="deduction",
                code="PENSION_EE",
                description="Employee workplace pension contribution",
                amount=pension.employee_amount,
                taxable=False,
                pensionable=False,
                niable=False,
                source="pension",
            )
        )
    if pension.employer_amount > 0:
        items.append(
            PayrollLineItem(
                tenant_id=tenant_id,
                pay_run_id=pay_run_id,
                pay_run_line_id=pay_run_id,
                employee_id=employee.id,
                item_type="employer_contribution",
                code="PENSION_ER",
                description="Employer workplace pension contribution",
                amount=pension.employer_amount,
                taxable=False,
                pensionable=False,
                niable=False,
                source="pension",
            )
        )
    return line, items


async def _paye_reference(db: AsyncSession, tax_year: int) -> PayeReference:
    result = await db.execute(
        select(PayeTaxYearReference).where(
            PayeTaxYearReference.tax_year == tax_year,
            PayeTaxYearReference.region == "uk",
        )
    )
    reference = result.scalar_one_or_none()
    if reference is None:
        return default_paye_reference(tax_year)
    return PayeReference(
        tax_year=reference.tax_year,
        personal_allowance=reference.personal_allowance,
        basic_rate_limit=reference.basic_rate_limit,
        higher_rate_limit=reference.higher_rate_limit,
        basic_rate=reference.basic_rate,
        higher_rate=reference.higher_rate,
        additional_rate=reference.additional_rate,
        emergency_tax_code=reference.emergency_tax_code,
        source=reference.source,
    )


async def _ni_reference(db: AsyncSession, tax_year: int) -> NationalInsuranceReference:
    result = await db.execute(
        select(NationalInsuranceTaxYearReference).where(
            NationalInsuranceTaxYearReference.tax_year == tax_year,
            NationalInsuranceTaxYearReference.region == "uk",
        )
    )
    reference = result.scalar_one_or_none()
    if reference is None:
        return default_ni_reference(tax_year)
    return NationalInsuranceReference(
        tax_year=reference.tax_year,
        lower_earnings_limit=reference.lower_earnings_limit,
        primary_threshold=reference.primary_threshold,
        secondary_threshold=reference.secondary_threshold,
        freeport_upper_secondary_threshold=reference.freeport_upper_secondary_threshold,
        investment_zone_upper_secondary_threshold=(
            reference.investment_zone_upper_secondary_threshold
        ),
        upper_secondary_threshold=reference.upper_secondary_threshold,
        apprentice_upper_secondary_threshold=reference.apprentice_upper_secondary_threshold,
        veterans_upper_secondary_threshold=reference.veterans_upper_secondary_threshold,
        upper_earnings_limit=reference.upper_earnings_limit,
        employee_main_rate=reference.employee_main_rate,
        employee_reduced_rate=reference.employee_reduced_rate,
        employee_deferred_rate=reference.employee_deferred_rate,
        employee_additional_rate=reference.employee_additional_rate,
        employer_rate=reference.employer_rate,
        source=reference.source,
    )


async def _tax_code_for_employee(
    db: AsyncSession,
    tenant_id: UUID,
    employee: Employee,
    payment_date: date,
) -> _TaxState:
    result = await db.execute(
        select(TaxCodeHistory)
        .where(
            TaxCodeHistory.tenant_id == tenant_id,
            TaxCodeHistory.employee_id == employee.id,
            TaxCodeHistory.effective_from <= payment_date,
            or_(
                TaxCodeHistory.effective_to.is_(None),
                TaxCodeHistory.effective_to >= payment_date,
            ),
        )
        .order_by(TaxCodeHistory.effective_from.desc(), TaxCodeHistory.created_at.desc())
        .limit(1)
    )
    history = result.scalar_one_or_none()
    if history is not None:
        return {
            "tax_code": history.tax_code,
            "tax_basis": cast(TaxBasis, history.tax_basis),
        }
    return {
        "tax_code": employee.tax_code,
        "tax_basis": infer_tax_basis(employee.tax_code),
    }


async def _previous_paye_ytd(
    db: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    payload: PayRunCreate,
) -> tuple[Decimal, Decimal]:
    result = await db.execute(
        select(
            func.coalesce(func.sum(PayrollRunLine.taxable_pay), Decimal("0.00")),
            func.coalesce(func.sum(PayrollRunLine.paye_tax), Decimal("0.00")),
        )
        .join(PayrollRun, PayrollRun.id == PayrollRunLine.pay_run_id)
        .join(PayPeriod, PayPeriod.id == PayrollRun.pay_period_id)
        .where(
            PayrollRunLine.tenant_id == tenant_id,
            PayrollRunLine.employee_id == employee_id,
            PayPeriod.tenant_id == tenant_id,
            PayPeriod.tax_year == payload.tax_year,
            PayPeriod.pay_frequency == payload.pay_frequency,
            PayPeriod.period_number < payload.period_number,
        )
    )
    previous_taxable_pay, previous_paye_tax = result.one()
    return (
        _money(Decimal(str(previous_taxable_pay or "0.00"))),
        _money(Decimal(str(previous_paye_tax or "0.00"))),
    )


async def _previous_ni_ytd(
    db: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    payload: PayRunCreate,
) -> tuple[Decimal, Decimal, Decimal]:
    result = await db.execute(
        select(
            func.coalesce(func.sum(PayrollRunLine.niable_pay), Decimal("0.00")),
            func.coalesce(func.sum(PayrollRunLine.employee_ni), Decimal("0.00")),
            func.coalesce(func.sum(PayrollRunLine.employer_ni), Decimal("0.00")),
        )
        .join(PayrollRun, PayrollRun.id == PayrollRunLine.pay_run_id)
        .join(PayPeriod, PayPeriod.id == PayrollRun.pay_period_id)
        .where(
            PayrollRunLine.tenant_id == tenant_id,
            PayrollRunLine.employee_id == employee_id,
            PayPeriod.tenant_id == tenant_id,
            PayPeriod.tax_year == payload.tax_year,
            PayPeriod.pay_frequency == payload.pay_frequency,
            PayPeriod.period_number < payload.period_number,
        )
    )
    previous_niable_pay, previous_employee_ni, previous_employer_ni = result.one()
    return (
        _money(Decimal(str(previous_niable_pay or "0.00"))),
        _money(Decimal(str(previous_employee_ni or "0.00"))),
        _money(Decimal(str(previous_employer_ni or "0.00"))),
    )


async def _append_ledger_entry(
    db: AsyncSession,
    tenant_id: UUID,
    pay_run: PayrollRun,
    period: PayPeriod,
    lines: list[PayrollRunLine],
    line_items: list[PayrollLineItem],
    statutory_allocations: dict[UUID, list[StatutoryPaymentAllocation]],
    *,
    pension_refunds: list[PensionRefund] | None = None,
    created_by_user_id: UUID | None,
    created_at: datetime,
) -> PayrollLedgerEntry:
    await _lock_tenant_ledger(db, tenant_id)
    previous = await db.execute(
        select(PayrollLedgerEntry)
        .where(PayrollLedgerEntry.tenant_id == tenant_id)
        .order_by(desc(PayrollLedgerEntry.sequence_number))
        .limit(1)
        .with_for_update()
    )
    previous_entry = previous.scalar_one_or_none()
    sequence_number = 1 if previous_entry is None else previous_entry.sequence_number + 1
    previous_hash = None if previous_entry is None else previous_entry.entry_hash

    payload = _ledger_payload(
        pay_run,
        period,
        lines,
        line_items,
        statutory_allocations,
        pension_refunds or [],
    )
    payload_hash = _hash_json(payload)
    entry_hash = sha256(
        f"{previous_hash or ''}:{payload_hash}:{sequence_number}:pay_run_calculated".encode()
    ).hexdigest()
    entry = PayrollLedgerEntry(
        tenant_id=tenant_id,
        pay_run_id=pay_run.id,
        sequence_number=sequence_number,
        entry_type="pay_run_calculated",
        payload_hash=payload_hash,
        previous_hash=previous_hash,
        entry_hash=entry_hash,
        payload=payload,
        created_by_user_id=created_by_user_id,
        created_at=created_at,
    )
    db.add(entry)
    await db.flush()
    return entry


async def _lock_tenant_ledger(db: AsyncSession, tenant_id: UUID) -> None:
    """Serialize tenant ledger appends before deriving the next chain sequence."""
    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        return

    await db.execute(
        text("SELECT pg_advisory_xact_lock(:lock_key)"),
        {"lock_key": _tenant_ledger_lock_key(tenant_id)},
    )


def _tenant_ledger_lock_key(tenant_id: UUID) -> int:
    high = tenant_id.int >> 64
    low = tenant_id.int & ((1 << 64) - 1)
    lock_key = (high ^ low) & ((1 << 64) - 1)
    if lock_key >= (1 << 63):
        lock_key -= 1 << 64
    return lock_key


def _ledger_payload(
    pay_run: PayrollRun,
    period: PayPeriod,
    lines: list[PayrollRunLine],
    line_items: list[PayrollLineItem],
    statutory_allocations: dict[UUID, list[StatutoryPaymentAllocation]],
    pension_refunds: list[PensionRefund],
) -> dict[str, object]:
    items_by_employee: dict[UUID, list[PayrollLineItem]] = defaultdict(list)
    for item in line_items:
        items_by_employee[item.employee_id].append(item)

    return {
        "calculation_version": pay_run.calculation_version,
        "pay_run_id": str(pay_run.id),
        "pay_period": {
            "id": str(period.id),
            "tax_year": period.tax_year,
            "period_number": period.period_number,
            "pay_frequency": period.pay_frequency,
            "period_start": period.period_start.isoformat(),
            "period_end": period.period_end.isoformat(),
            "payment_date": period.payment_date.isoformat(),
        },
        "totals": {
            "employee_count": pay_run.employee_count,
            "gross_earnings": str(pay_run.gross_earnings),
            "total_paye_tax": str(pay_run.total_paye_tax),
            "total_employee_ni": str(pay_run.total_employee_ni),
            "total_employer_ni": str(pay_run.total_employer_ni),
            "total_employee_pension": str(pay_run.total_employee_pension),
            "total_employer_pension": str(pay_run.total_employer_pension),
            "total_deductions": str(pay_run.total_deductions),
            "net_pay": str(pay_run.net_pay),
            "employer_payroll_cost": str(pay_run.employer_payroll_cost),
            "currency": pay_run.currency,
        },
        "lines": [
            {
                "employee_id": str(line.employee_id),
                "employee_number": line.employee_number,
                "employee_name": line.employee_name,
                "contract_id": str(line.contract_id),
                "base_salary": str(line.base_salary),
                "additional_earnings": str(line.additional_earnings),
                "gross_pay": str(line.gross_pay),
                "taxable_pay": str(line.taxable_pay),
                "paye_tax": str(line.paye_tax),
                "tax_code": line.tax_code,
                "tax_basis": line.tax_basis,
                "tax_allowance": str(line.tax_allowance),
                "tax_due_to_date": str(line.tax_due_to_date),
                "tax_paid_to_date": str(line.tax_paid_to_date),
                "ni_category": line.ni_category,
                "niable_pay": str(line.niable_pay),
                "employee_ni": str(line.employee_ni),
                "employer_ni": str(line.employer_ni),
                "ni_calculation_basis": line.ni_calculation_basis,
                "ni_primary_threshold": str(line.ni_primary_threshold),
                "ni_secondary_threshold": str(line.ni_secondary_threshold),
                "ni_upper_earnings_limit": str(line.ni_upper_earnings_limit),
                "employee_ni_due_to_date": str(line.employee_ni_due_to_date),
                "employee_ni_paid_to_date": str(line.employee_ni_paid_to_date),
                "employer_ni_due_to_date": str(line.employer_ni_due_to_date),
                "employer_ni_paid_to_date": str(line.employer_ni_paid_to_date),
                "qualifying_earnings": str(line.qualifying_earnings),
                "employee_pension": str(line.employee_pension),
                "employer_pension": str(line.employer_pension),
                "pension_scheme_id": str(line.pension_scheme_id) if line.pension_scheme_id else None,
                "total_deductions": str(line.total_deductions),
                "net_pay": str(line.net_pay),
                "items": [
                    {
                        "item_type": item.item_type,
                        "code": item.code,
                        "description": item.description,
                        "amount": str(item.amount),
                        "taxable": item.taxable,
                        "pensionable": item.pensionable,
                        "niable": item.niable,
                        "source": item.source,
                        "statutory_allocation_id": (
                            str(item.statutory_allocation_id)
                            if item.statutory_allocation_id is not None
                            else None
                        ),
                    }
                    for item in items_by_employee[line.employee_id]
                ],
            }
            for line in lines
        ],
        "pension_refunds": [
            {
                "refund_id": str(refund.id),
                "membership_id": str(refund.membership_id),
                "employee_id": str(refund.employee_id),
                "pay_run_line_id": str(refund.pay_run_line_id) if refund.pay_run_line_id else None,
                "employee_amount": str(refund.employee_amount),
                "employer_amount": str(refund.employer_amount),
            }
            for refund in pension_refunds
        ],
        "statutory_allocations": [
            {
                "allocation_id": str(allocation.id),
                "claim_id": str(allocation.claim_id),
                "employee_id": str(allocation.employee_id),
                "pay_run_line_id": (
                    str(allocation.pay_run_line_id)
                    if allocation.pay_run_line_id is not None
                    else None
                ),
                "payment_type": allocation.payment_type,
                "amount": str(allocation.amount),
                "calculation_hash": allocation.calculation_hash,
            }
            for employee_allocations in statutory_allocations.values()
            for allocation in employee_allocations
        ],
    }


def _hash_json(value: dict[str, object]) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()
