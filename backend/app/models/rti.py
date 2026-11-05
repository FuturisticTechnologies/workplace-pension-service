"""HMRC RTI/FPS/EPS integration models."""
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
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPkMixin


class HmrcConnection(UUIDPkMixin, TimestampMixin, Base):
    """Per-tenant HMRC gateway connection metadata.

    Credential material is intentionally represented by a secret reference only;
    the application never stores sender passwords or OAuth secrets in plaintext.
    """

    __tablename__ = "hmrc_connections"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "environment",
            name="uq_hmrc_connections_tenant_environment",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment: Mapped[str] = mapped_column(String(20), nullable=False, default="sandbox")
    auth_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="transaction_engine"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="not_configured")
    sender_id_mask: Mapped[str | None] = mapped_column(String(64), nullable=True)
    credential_secret_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vendor_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    product_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class EmployeeRtiProfile(UUIDPkMixin, TimestampMixin, Base):
    """Employee-level fields required to construct an RTI FPS envelope."""

    __tablename__ = "employee_rti_profiles"
    __table_args__ = (
        UniqueConstraint("employee_id", name="uq_employee_rti_profiles_employee_id"),
        UniqueConstraint(
            "tenant_id",
            "payroll_id",
            name="uq_employee_rti_profiles_tenant_payroll_id",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str | None] = mapped_column(String(35), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(1), nullable=True)
    address_line_1: Mapped[str | None] = mapped_column(String(100), nullable=True)
    address_line_2: Mapped[str | None] = mapped_column(String(100), nullable=True)
    city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    county: Mapped[str | None] = mapped_column(String(80), nullable=True)
    postcode: Mapped[str | None] = mapped_column(String(12), nullable=True)
    country: Mapped[str] = mapped_column(String(2), nullable=False, default="GB")
    payroll_id: Mapped[str] = mapped_column(String(35), nullable=False)
    old_payroll_id: Mapped[str | None] = mapped_column(String(35), nullable=True)
    payroll_id_changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    irregular_payment_pattern: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    hours_normally_worked: Mapped[str | None] = mapped_column(String(1), nullable=True)
    starter_declaration: Mapped[str | None] = mapped_column(String(1), nullable=True)
    workplace_postcode: Mapped[str | None] = mapped_column(String(12), nullable=True)
    leaving_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    payment_after_leaving: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class RtiSubmission(UUIDPkMixin, TimestampMixin, Base):
    """Outbound HMRC RTI submission with deterministic hashes and redacted evidence."""

    __tablename__ = "rti_submissions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pay_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("pay_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    submission_type: Mapped[str] = mapped_column(String(10), nullable=False, default="FPS")
    environment: Mapped[str] = mapped_column(String(20), nullable=False, default="sandbox")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    tax_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_number: Mapped[int] = mapped_column(Integer, nullable=False)
    tax_month: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    correction_of_submission_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rti_submissions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    correlation_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    conversation_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    message_class: Mapped[str] = mapped_column(
        String(80), nullable=False, default="HMRC-PAYE-RTI-FPS"
    )
    gateway_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    final_submission_for_year: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    late_reporting_reason: Mapped[str | None] = mapped_column(String(1), nullable=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    xml_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    irmark: Mapped[str] = mapped_column(String(64), nullable=False)
    redacted_xml_preview: Mapped[str] = mapped_column(Text, nullable=False)
    xml_payload: Mapped[str] = mapped_column(Text, nullable=False)
    validation_errors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    hmrc_response_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    hmrc_response_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    hmrc_correlation_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retry_after_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class RtiEpsDetail(UUIDPkMixin, TimestampMixin, Base):
    """Employer Payment Summary values stored separately from FPS employee data."""

    __tablename__ = "rti_eps_details"
    __table_args__ = (
        UniqueConstraint("submission_id", name="uq_rti_eps_details_submission_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rti_submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tax_year: Mapped[int] = mapped_column(Integer, nullable=False)
    tax_month: Mapped[int] = mapped_column(Integer, nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    no_payment_for_period: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    period_of_inactivity_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_of_inactivity_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    employment_allowance_claim: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    apprenticeship_levy_due_ytd: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0
    )
    cis_deductions_suffered_ytd: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0
    )
    smp_recovered_ytd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    smp_compensation_ytd: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0
    )
    spp_recovered_ytd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    spp_compensation_ytd: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0
    )
    sap_recovered_ytd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    sap_compensation_ytd: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0
    )
    shpp_recovered_ytd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    shpp_compensation_ytd: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0
    )
    spbp_recovered_ytd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    spbp_compensation_ytd: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0
    )


class RtiSubmissionAttempt(UUIDPkMixin, Base):
    """Append-only transmission attempt log for an RTI submission."""

    __tablename__ = "rti_submission_attempts"
    __table_args__ = (
        UniqueConstraint(
            "submission_id",
            "attempt_number",
            name="uq_rti_submission_attempts_submission_number",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rti_submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    endpoint_url: Mapped[str] = mapped_column(String(500), nullable=False)
    request_xml_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    response_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    redacted_response_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RtiSubmissionEvent(UUIDPkMixin, Base):
    """Append-only status/event stream for HMRC submission evidence."""

    __tablename__ = "rti_submission_events"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rti_submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RtiRetryJob(UUIDPkMixin, TimestampMixin, Base):
    """Retry queue entry for transient RTI transmission or polling failures."""

    __tablename__ = "rti_retry_jobs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rti_submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued", index=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    attempts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class RtiReconciliationItem(UUIDPkMixin, TimestampMixin, Base):
    """Expected-versus-HMRC reconciliation outcome for an RTI submission."""

    __tablename__ = "rti_reconciliation_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rti_submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tax_year: Mapped[int] = mapped_column(Integer, nullable=False)
    tax_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_number: Mapped[int] = mapped_column(Integer, nullable=False)
    item_type: Mapped[str] = mapped_column(String(40), nullable=False, default="submission")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open", index=True)
    expected_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    hmrc_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    difference_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    hmrc_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    resolution_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
