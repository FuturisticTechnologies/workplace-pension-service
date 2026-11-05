"""Schemas for HMRC RTI FPS/EPS workflows."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

HmrcEnvironment = Literal["sandbox", "production"]
RtiStatus = Literal[
    "draft",
    "validated",
    "submitted",
    "accepted",
    "rejected",
    "errored",
    "retry_pending",
    "polling",
    "correction_required",
    "reconciled",
]
GenderCode = Literal["M", "F", "U"]
HoursNormallyWorkedCode = Literal["A", "B", "C", "D", "E"]
StarterDeclarationCode = Literal["A", "B", "C"]
LateReportingReasonCode = Literal["A", "B", "C", "D", "E", "F", "G", "H"]


class HmrcConnectionUpsert(BaseModel):
    environment: HmrcEnvironment = "sandbox"
    auth_mode: Literal["transaction_engine", "oauth"] = "transaction_engine"
    status: Literal["not_configured", "configured"] = "configured"
    sender_id_mask: str | None = Field(default=None, max_length=64)
    credential_secret_ref: str | None = Field(default=None, max_length=255)
    vendor_id: str | None = Field(default=None, max_length=80)
    product_id: str | None = Field(default=None, max_length=80)

    @field_validator(
        "sender_id_mask",
        "credential_secret_ref",
        "vendor_id",
        "product_id",
        mode="before",
    )
    @classmethod
    def _strip_optional(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class HmrcConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    environment: str
    auth_mode: str
    status: str
    sender_id_mask: str | None
    credential_secret_ref: str | None
    vendor_id: str | None
    product_id: str | None
    last_tested_at: datetime | None
    created_at: datetime
    updated_at: datetime


class EmployeeRtiProfileUpsert(BaseModel):
    title: str | None = Field(default=None, max_length=35)
    date_of_birth: date | None = None
    gender: GenderCode | None = None
    address_line_1: str | None = Field(default=None, max_length=100)
    address_line_2: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=80)
    county: str | None = Field(default=None, max_length=80)
    postcode: str | None = Field(default=None, max_length=12)
    country: str = Field(default="GB", min_length=2, max_length=2)
    payroll_id: str | None = Field(default=None, max_length=35)
    old_payroll_id: str | None = Field(default=None, max_length=35)
    payroll_id_changed: bool = False
    irregular_payment_pattern: bool = False
    hours_normally_worked: HoursNormallyWorkedCode | None = None
    starter_declaration: StarterDeclarationCode | None = None
    workplace_postcode: str | None = Field(default=None, max_length=12)
    leaving_date: date | None = None
    payment_after_leaving: bool = False

    @field_validator(
        "title",
        "address_line_1",
        "address_line_2",
        "city",
        "county",
        "postcode",
        "payroll_id",
        "old_payroll_id",
        "workplace_postcode",
        mode="before",
    )
    @classmethod
    def _strip_text(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator(
        "gender",
        "hours_normally_worked",
        "starter_declaration",
        "country",
        mode="before",
    )
    @classmethod
    def _uppercase_code(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("postcode", "workplace_postcode", mode="after")
    @classmethod
    def _normalize_postcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.replace(" ", "").upper()

    @model_validator(mode="after")
    def _payroll_id_change_has_old_value(self) -> EmployeeRtiProfileUpsert:
        if self.payroll_id_changed and not self.old_payroll_id:
            raise ValueError("old_payroll_id is required when payroll_id_changed is true")
        return self


class EmployeeRtiProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    employee_id: UUID
    title: str | None
    date_of_birth: date | None
    gender: str | None
    address_line_1: str | None
    address_line_2: str | None
    city: str | None
    county: str | None
    postcode: str | None
    country: str
    payroll_id: str
    old_payroll_id: str | None
    payroll_id_changed: bool
    irregular_payment_pattern: bool
    hours_normally_worked: str | None
    starter_declaration: str | None
    workplace_postcode: str | None
    leaving_date: date | None
    payment_after_leaving: bool
    created_at: datetime
    updated_at: datetime


class EmployeeRtiProfileRow(BaseModel):
    employee_id: UUID
    employee_number: str
    employee_name: str
    national_insurance_number_mask: str
    profile: EmployeeRtiProfileRead | None = None


class RtiReadinessIssue(BaseModel):
    severity: Literal["error", "warning"]
    code: str
    message: str
    employee_id: UUID | None = None
    employee_name: str | None = None


class RtiReadinessRead(BaseModel):
    ready: bool
    pay_run_id: UUID
    tenant_id: UUID
    issue_count: int
    warning_count: int
    employee_count: int
    issues: list[RtiReadinessIssue]


class EpsReadinessRead(BaseModel):
    ready: bool
    tenant_id: UUID
    tax_year: int
    tax_month: int
    issue_count: int
    warning_count: int
    issues: list[RtiReadinessIssue]


class FpsDraftCreate(BaseModel):
    environment: HmrcEnvironment = "sandbox"
    final_submission_for_year: bool = False
    late_reporting_reason: LateReportingReasonCode | None = None
    force_replace_draft: bool = False

    @field_validator("late_reporting_reason", mode="before")
    @classmethod
    def _uppercase_late_reason(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip().upper()
            return stripped or None
        return value


class EpsDraftCreate(BaseModel):
    environment: HmrcEnvironment = "sandbox"
    tax_year: int = Field(ge=2026, le=2100)
    tax_month: int = Field(ge=1, le=12)
    period_start: date
    period_end: date
    no_payment_for_period: bool = False
    period_of_inactivity_from: date | None = None
    period_of_inactivity_to: date | None = None
    employment_allowance_claim: bool = False
    apprenticeship_levy_due_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    cis_deductions_suffered_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    smp_recovered_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    smp_compensation_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    spp_recovered_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    spp_compensation_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    sap_recovered_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    sap_compensation_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    shpp_recovered_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    shpp_compensation_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    spbp_recovered_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    spbp_compensation_ytd: Decimal = Field(default=Decimal("0.00"), ge=0)
    auto_calculate_statutory_recoveries: bool = True
    correction_of_submission_id: UUID | None = None
    force_replace_draft: bool = False

    @model_validator(mode="after")
    def _validate_periods(self) -> EpsDraftCreate:
        if self.period_end < self.period_start:
            raise ValueError("period_end must be on or after period_start")
        inactivity_values = [
            self.period_of_inactivity_from,
            self.period_of_inactivity_to,
        ]
        if any(inactivity_values) and not all(inactivity_values):
            raise ValueError(
                "period_of_inactivity_from and period_of_inactivity_to must be supplied together"
            )
        if (
            self.period_of_inactivity_from
            and self.period_of_inactivity_to
            and self.period_of_inactivity_to < self.period_of_inactivity_from
        ):
            raise ValueError(
                "period_of_inactivity_to must be on or after period_of_inactivity_from"
            )
        return self


class RtiSubmitRequest(BaseModel):
    dry_run: bool = True


class RtiPollRequest(BaseModel):
    dry_run: bool = True
    hmrc_status: Literal["accepted", "rejected", "pending"] | None = None
    hmrc_amount: Decimal | None = None
    response_message: str | None = Field(default=None, max_length=500)


class RtiRetryRequest(BaseModel):
    reason: str = Field(default="Manual retry requested", max_length=500)
    max_attempts: int = Field(default=3, ge=1, le=10)
    next_attempt_at: datetime | None = None


class RtiRetryProcessRequest(BaseModel):
    dry_run: bool = True
    limit: int = Field(default=10, ge=1, le=50)


class RtiCorrectionDraftCreate(BaseModel):
    reason: str = Field(default="Correction to earlier RTI submission", max_length=500)
    late_reporting_reason: LateReportingReasonCode = "H"
    force_replace_draft: bool = True
    eps: EpsDraftCreate | None = None


class RtiReconciliationResolve(BaseModel):
    resolution_note: str = Field(min_length=3, max_length=500)


class RtiEnvelopeEncryptionSweepRead(BaseModel):
    tenant_id: UUID
    scanned: int
    encrypted: int
    remaining_plaintext: int


class RtiSubmissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    pay_run_id: UUID | None
    submission_type: str
    environment: str
    status: str
    tax_year: int
    period_number: int
    tax_month: int | None
    period_start: date | None
    period_end: date | None
    correction_of_submission_id: UUID | None
    correlation_id: str
    conversation_id: str | None
    message_class: str
    gateway_test: bool
    final_submission_for_year: bool
    late_reporting_reason: str | None
    payload_hash: str
    xml_hash: str
    irmark: str
    redacted_xml_preview: str
    validation_errors: list[dict[str, Any]]
    hmrc_response_code: str | None
    hmrc_response_message: str | None
    hmrc_correlation_id: str | None
    submitted_at: datetime | None
    accepted_at: datetime | None
    rejected_at: datetime | None
    retry_after_at: datetime | None
    reconciled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RtiEpsDetailRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    submission_id: UUID
    tax_year: int
    tax_month: int
    period_start: date
    period_end: date
    no_payment_for_period: bool
    period_of_inactivity_from: date | None
    period_of_inactivity_to: date | None
    employment_allowance_claim: bool
    apprenticeship_levy_due_ytd: Decimal
    cis_deductions_suffered_ytd: Decimal
    smp_recovered_ytd: Decimal
    smp_compensation_ytd: Decimal
    spp_recovered_ytd: Decimal
    spp_compensation_ytd: Decimal
    sap_recovered_ytd: Decimal
    sap_compensation_ytd: Decimal
    shpp_recovered_ytd: Decimal
    shpp_compensation_ytd: Decimal
    spbp_recovered_ytd: Decimal
    spbp_compensation_ytd: Decimal
    created_at: datetime
    updated_at: datetime


class RtiSubmissionAttemptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    submission_id: UUID
    attempt_number: int
    endpoint_url: str
    request_xml_hash: str
    http_status: int | None
    response_code: str | None
    response_message: str | None
    redacted_response_body: str | None
    error_type: str | None
    started_at: datetime
    completed_at: datetime | None


class RtiSubmissionEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    submission_id: UUID
    event_type: str
    from_status: str | None
    to_status: str | None
    payload: dict[str, Any]
    created_by_user_id: UUID | None
    created_at: datetime


class RtiRetryJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    submission_id: UUID
    status: str
    reason: str
    attempts_count: int
    max_attempts: int
    next_attempt_at: datetime
    locked_at: datetime | None
    last_error: str | None
    created_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class RtiRetryProcessRead(BaseModel):
    processed: int
    accepted: int
    failed: int
    queued_remaining: int


class RtiReconciliationItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    submission_id: UUID
    tax_year: int
    tax_month: int | None
    period_number: int
    item_type: str
    status: str
    expected_amount: Decimal
    hmrc_amount: Decimal | None
    difference_amount: Decimal
    hmrc_reference: str | None
    description: str
    resolved_at: datetime | None
    resolved_by_user_id: UUID | None
    resolution_note: str | None
    created_at: datetime
    updated_at: datetime
