"""Milestone 9 workplace pension and provider evidence models."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPkMixin


class PensionRateReference(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_rate_references"
    __table_args__ = (UniqueConstraint("tax_year", "rule_version", name="uq_pension_rate_tax_year_version"),)

    tax_year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date] = mapped_column(Date, nullable=False)
    annual_earnings_trigger: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    annual_lower_qualifying_earnings: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    annual_upper_qualifying_earnings: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    period_thresholds: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    minimum_total_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    minimum_employer_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False)


class PensionScheme(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_schemes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "scheme_reference", name="uq_pension_scheme_tenant_reference"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    scheme_reference: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    contribution_basis: Mapped[str] = mapped_column(String(32), nullable=False, default="qualifying_earnings")
    tax_relief_method: Mapped[str] = mapped_column(String(32), nullable=False, default="net_pay")
    employee_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False, default=Decimal("0.0500"))
    employer_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False, default=Decimal("0.0300"))
    credential_secret_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sandbox: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class PensionMembership(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "scheme_id", name="uq_pension_membership_employee_scheme"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    scheme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pension_schemes.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    enrolment_date: Mapped[date] = mapped_column(Date, nullable=False)
    opt_out_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    opt_out_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    provider_member_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    employee_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    employer_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    last_reenrolment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class PensionPostponement(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_postponements"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "deferral_date", name="uq_pension_postponement_employee_deferral"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    scheme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pension_schemes.id", ondelete="CASCADE"), nullable=False, index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    deferral_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    notice_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class PensionAssessment(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_assessments"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "pay_period_id", name="uq_pension_assessment_employee_period"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    pay_period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_periods.id", ondelete="CASCADE"), nullable=False, index=True)
    assessment_date: Mapped[date] = mapped_column(Date, nullable=False)
    worker_category: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    trigger_met: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    qualifying_earnings: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class PensionContribution(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_contributions"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "pay_run_id", "scheme_id", name="uq_pension_contribution_run_employee_scheme"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    scheme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pension_schemes.id", ondelete="RESTRICT"), nullable=False, index=True)
    pay_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    pay_run_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payroll_run_lines.id", ondelete="SET NULL"), nullable=True, index=True)
    qualifying_earnings: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    employee_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    employer_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    employee_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    employer_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="calculated")
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False)
    calculation_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class PensionRefund(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_refunds"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    membership_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pension_memberships.id", ondelete="CASCADE"), nullable=False, index=True)
    scheme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pension_schemes.id", ondelete="RESTRICT"), nullable=False, index=True)
    employee_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    employer_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    pay_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pay_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    pay_run_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payroll_run_lines.id", ondelete="SET NULL"), nullable=True)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class PensionSubmissionBatch(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_submission_batches"
    __table_args__ = (UniqueConstraint("tenant_id", "scheme_id", "idempotency_key", name="uq_pension_batch_idempotency"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    scheme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pension_schemes.id", ondelete="RESTRICT"), nullable=False, index=True)
    pay_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    response_evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class PensionSubmissionEvent(UUIDPkMixin, Base):
    __tablename__ = "pension_submission_events"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pension_submission_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PensionNotice(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "pension_notices"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "notice_type", "trigger_date", name="uq_pension_notice_employee_type_date"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    notice_type: Mapped[str] = mapped_column(String(32), nullable=False)
    worker_category: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(String(2000), nullable=False)
