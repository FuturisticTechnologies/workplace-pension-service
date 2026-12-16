"""Milestone 9 pension API contracts."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _add_months(value: date, months: int) -> date:
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    day = min(value.day, [31, 29 if year % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


class PensionSchemeCreate(BaseModel):
    provider_code: Literal["dry_run", "nest", "peoples_pension"]
    name: str = Field(min_length=2, max_length=160)
    scheme_reference: str = Field(min_length=2, max_length=120)
    contribution_basis: str = "qualifying_earnings"
    tax_relief_method: str = "net_pay"
    employee_rate: Decimal = Field(default=Decimal("0.0500"), ge=0, le=1, decimal_places=4)
    employer_rate: Decimal = Field(default=Decimal("0.0300"), ge=0, le=1, decimal_places=4)
    credential_secret_ref: str | None = Field(default=None, max_length=255)
    sandbox: bool = True

    @field_validator("provider_code", "contribution_basis", "tax_relief_method", mode="before")
    @classmethod
    def _normalize_code(cls, value: str) -> str:
        return str(value).strip().lower()

    @model_validator(mode="after")
    def _minimum_rates(self) -> PensionSchemeCreate:
        if self.employer_rate < Decimal("0.03") or self.employee_rate + self.employer_rate < Decimal("0.08"):
            raise ValueError("Pension rates must be at least 3% employer and 8% total")
        return self


class PensionSchemeRead(PensionSchemeCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    status: str
    created_at: datetime
    updated_at: datetime


class PensionAssessmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    employee_id: UUID
    pay_period_id: UUID
    assessment_date: date
    worker_category: str
    status: str
    trigger_met: bool
    qualifying_earnings: Decimal
    rule_version: str
    reason: str
    evidence: dict[str, object]
    created_at: datetime


class PensionMembershipRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    employee_id: UUID
    scheme_id: UUID
    status: str
    enrolment_date: date
    opt_out_deadline: date | None
    opt_out_date: date | None
    provider_member_reference: str | None
    employee_rate: Decimal
    employer_rate: Decimal
    last_reenrolment_date: date | None
    created_at: datetime


class PensionPostponementCreate(BaseModel):
    employee_id: UUID
    scheme_id: UUID
    start_date: date
    deferral_date: date
    reason: str = Field(min_length=3, max_length=255)

    @model_validator(mode="after")
    def _maximum_period(self) -> PensionPostponementCreate:
        if self.deferral_date < self.start_date or self.deferral_date > _add_months(self.start_date, 3):
            raise ValueError("Postponement must be no longer than three months")
        return self


class PensionPostponementRead(PensionPostponementCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    notice_sent_at: datetime | None
    status: str
    created_at: datetime


class PensionContributionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    employee_id: UUID
    scheme_id: UUID
    pay_run_id: UUID
    pay_run_line_id: UUID | None
    qualifying_earnings: Decimal
    employee_rate: Decimal
    employer_rate: Decimal
    employee_amount: Decimal
    employer_amount: Decimal
    total_amount: Decimal
    status: str
    rule_version: str
    calculation_hash: str
    evidence: dict[str, object]
    created_at: datetime


class PensionSubmissionCreate(BaseModel):
    scheme_id: UUID
    pay_run_id: UUID
    dry_run: bool = True


class PensionSubmissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    scheme_id: UUID
    pay_run_id: UUID
    status: str
    idempotency_key: str
    payload_hash: str
    provider_reference: str | None
    response_evidence: dict[str, object]
    created_at: datetime


class PensionNoticeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    employee_id: UUID
    notice_type: str
    worker_category: str
    trigger_date: date
    due_date: date
    status: str
    issued_at: datetime | None
    subject: str
    body: str


class PensionNoticeOverdueRead(PensionNoticeRead):
    days_overdue: int
