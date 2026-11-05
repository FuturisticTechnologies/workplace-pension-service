"""Milestone 8 statutory pay claims, absence evidence and allocations."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    event,
    inspect,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.orm.state import InstanceState

from app.models.base import Base, TimestampMixin, UUIDPkMixin


class StatutoryPaymentRateReference(UUIDPkMixin, TimestampMixin, Base):
    """Versioned statutory payment rates sourced from the annual HMRC tables."""

    __tablename__ = "statutory_payment_rate_references"
    __table_args__ = (
        UniqueConstraint(
            "tax_year",
            "payment_type",
            "effective_from",
            "rule_version",
            name="uq_statutory_rates_tax_year_payment_type",
        ),
    )

    tax_year: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_type: Mapped[str] = mapped_column(String(3), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date] = mapped_column(Date, nullable=False)
    standard_weekly_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    earnings_percentage: Mapped[Decimal] = mapped_column(
        Numeric(7, 4), nullable=False, default=Decimal("0.80")
    )
    earnings_threshold: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    max_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=39)
    recovery_percentage: Mapped[Decimal] = mapped_column(
        Numeric(7, 4), nullable=False, default=Decimal("0.92")
    )
    compensation_percentage: Mapped[Decimal] = mapped_column(
        Numeric(7, 4), nullable=False, default=Decimal("0.00")
    )
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False)


class StatutoryPaymentClaim(UUIDPkMixin, TimestampMixin, Base):
    """A controlled SSP, SMP or SPP claim awaiting calculation/approval."""

    __tablename__ = "statutory_payment_claims"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "employee_id",
            "payment_type",
            "claim_start_date",
            name="uq_statutory_claim_employee_start_type",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tax_year: Mapped[int] = mapped_column(Integer, nullable=False, default=2026, index=True)
    payment_type: Mapped[str] = mapped_column(String(3), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    claim_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    claim_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    intended_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    qualifying_week: Mapped[date | None] = mapped_column(Date, nullable=True)
    requested_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    replaces_contract_pay: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    relationship_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    qualifying_weekdays: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=list, server_default="[0, 1, 2, 3, 4]"
    )
    evidence_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    no_evidence_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    eligibility_result: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict, server_default="{}"
    )
    eligibility_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False, default="m8-2026-27-v1")
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class SicknessAbsenceEpisode(UUIDPkMixin, TimestampMixin, Base):
    """Evidence for the qualifying days and continuity of an SSP absence."""

    __tablename__ = "sickness_absence_episodes"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("statutory_payment_claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    first_sick_date: Mapped[date] = mapped_column(Date, nullable=False)
    last_sick_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    qualifying_weekdays: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=list, server_default="[0, 1, 2, 3, 4]"
    )
    linked_episode_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sickness_absence_episodes.id", ondelete="SET NULL"), nullable=True
    )
    started_before_2026_04_06: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    fit_note_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence_received_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class StatutoryPaymentAllocation(UUIDPkMixin, TimestampMixin, Base):
    """Immutable calculation evidence linking statutory pay to a pay run line."""

    __tablename__ = "statutory_payment_allocations"
    __table_args__ = (
        UniqueConstraint(
            "claim_id",
            "pay_run_id",
            "payment_period_start",
            name="uq_statutory_allocations_claim_run_period",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("statutory_payment_claims.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pay_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pay_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pay_run_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payroll_run_lines.id", ondelete="SET NULL"), nullable=True, index=True
    )
    payment_type: Mapped[str] = mapped_column(String(3), nullable=False)
    payment_period_start: Mapped[date] = mapped_column(Date, nullable=False)
    payment_period_end: Mapped[date] = mapped_column(Date, nullable=False)
    eligible_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    weeks_paid: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=Decimal("0"))
    weekly_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    daily_rate: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    recoverable_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    compensation_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="allocated")
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False)
    calculation_evidence: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict, server_default="{}"
    )
    calculation_hash: Mapped[str] = mapped_column(String(64), nullable=False)


_ALLOCATION_IMMUTABLE_FIELDS = (
    "tenant_id",
    "claim_id",
    "employee_id",
    "pay_run_id",
    "payment_type",
    "payment_period_start",
    "payment_period_end",
    "eligible_days",
    "weeks_paid",
    "weekly_rate",
    "daily_rate",
    "amount",
    "recoverable_amount",
    "compensation_amount",
    "status",
    "rule_version",
    "calculation_evidence",
    "calculation_hash",
)


@event.listens_for(StatutoryPaymentAllocation, "before_update")
def _prevent_allocation_mutation(_mapper: object, _connection: object, target: object) -> None:
    state = cast(InstanceState[Any], inspect(target))
    if any(state.attrs[name].history.has_changes() for name in _ALLOCATION_IMMUTABLE_FIELDS):
        raise ValueError("Statutory payment allocations are immutable after creation")
    link_history = state.attrs.pay_run_line_id.history
    if (
        not link_history.has_changes()
        or not link_history.added
        or any(value is None for value in link_history.added)
        or any(value is not None for value in link_history.deleted)
    ):
        raise ValueError("Statutory allocation links may only be set once")


@event.listens_for(StatutoryPaymentAllocation, "before_delete")
def _prevent_allocation_delete(
    _mapper: object,
    _connection: object,
    _target: object,
) -> None:
    raise ValueError("Statutory payment allocations cannot be deleted")
