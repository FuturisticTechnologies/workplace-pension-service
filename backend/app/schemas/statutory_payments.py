"""Milestone 8 statutory payments API schemas."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PaymentType = Literal["SSP", "SMP", "SPP"]
SPP_RELATIONSHIPS = frozenset({"father", "partner", "adopter", "intended_parent"})


class StatutoryPaymentRateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tax_year: int
    payment_type: str
    effective_from: date
    effective_to: date
    standard_weekly_rate: Decimal
    earnings_percentage: Decimal
    earnings_threshold: Decimal
    max_weeks: int
    recovery_percentage: Decimal
    compensation_percentage: Decimal
    source_reference: str
    rule_version: str


class StatutoryPaymentClaimCreate(BaseModel):
    employee_id: UUID
    tax_year: int = Field(default=2026, ge=2026, le=2100)
    payment_type: PaymentType
    claim_start_date: date
    claim_end_date: date | None = None
    due_date: date | None = None
    event_date: date | None = None
    intended_start_date: date | None = None
    requested_weeks: int = Field(default=1, ge=1, le=2)
    replaces_contract_pay: bool = True
    relationship_type: str | None = Field(default=None, max_length=40)
    qualifying_weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])
    evidence_reference: str | None = Field(default=None, max_length=255)
    no_evidence_required: bool = False

    @field_validator("qualifying_weekdays")
    @classmethod
    def _weekdays_are_valid(cls, value: list[int]) -> list[int]:
        normalized = sorted(set(value))
        if not normalized or any(day < 0 or day > 6 for day in normalized):
            raise ValueError("qualifying_weekdays must contain weekday numbers from 0 to 6")
        return normalized

    @field_validator("relationship_type", mode="before")
    @classmethod
    def _normalize_relationship_type(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower().replace(" ", "_")
        return {"husband": "partner", "wife": "partner"}.get(normalized, normalized)

    @model_validator(mode="after")
    def _type_specific_fields(self) -> StatutoryPaymentClaimCreate:
        if self.claim_end_date and self.claim_end_date < self.claim_start_date:
            raise ValueError("claim_end_date must be on or after claim_start_date")
        if self.payment_type == "SMP" and self.due_date is None:
            raise ValueError("SMP claims require due_date")
        if self.payment_type == "SPP":
            if self.event_date is None:
                raise ValueError("SPP claims require event_date")
            if self.due_date is None:
                raise ValueError("SPP claims require the expected week of childbirth")
            if self.relationship_type not in SPP_RELATIONSHIPS:
                raise ValueError(
                    "SPP relationship_type must be father, partner, adopter or intended_parent"
                )
            if self.intended_start_date and self.intended_start_date < self.event_date:
                raise ValueError("SPP payment cannot start before the event date")
        tax_year_start = date(
            self.tax_year,
            4,
            5 if self.payment_type == "SMP" else 6,
        )
        tax_year_end = date(self.tax_year + 1, 4, 5)
        transition_ssp = (
            self.payment_type == "SSP"
            and self.claim_start_date < tax_year_start
            and self.claim_start_date >= tax_year_start - timedelta(weeks=28)
            and (self.claim_end_date is None or self.claim_end_date >= tax_year_start)
        )
        if not transition_ssp and not tax_year_start <= self.claim_start_date <= tax_year_end:
            raise ValueError("claim_start_date must fall within the selected tax year")
        if self.claim_end_date and self.claim_end_date > tax_year_end:
            raise ValueError("claim_end_date cannot exceed the selected tax year")
        if self.intended_start_date and self.intended_start_date < self.claim_start_date:
            raise ValueError("intended_start_date cannot be before claim_start_date")
        return self


class StatutoryPaymentClaimUpdate(BaseModel):
    claim_end_date: date | None = None
    intended_start_date: date | None = None
    requested_weeks: int | None = Field(default=None, ge=1, le=2)
    replaces_contract_pay: bool | None = None
    evidence_reference: str | None = Field(default=None, max_length=255)
    no_evidence_required: bool | None = None


class StatutoryPaymentClaimRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    employee_id: UUID
    tax_year: int
    payment_type: str
    status: str
    claim_start_date: date
    claim_end_date: date | None
    due_date: date | None
    event_date: date | None
    intended_start_date: date | None
    qualifying_week: date | None
    requested_weeks: int
    replaces_contract_pay: bool
    relationship_type: str | None
    qualifying_weekdays: list[int]
    evidence_reference: str | None
    no_evidence_required: bool
    eligibility_result: dict[str, Any]
    eligibility_reason: str | None
    rule_version: str
    approved_by_user_id: UUID | None
    approved_at: datetime | None
    created_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class SicknessAbsenceCreate(BaseModel):
    first_sick_date: date
    last_sick_date: date | None = None
    qualifying_weekdays: list[int] | None = None
    linked_episode_id: UUID | None = None
    fit_note_reference: str | None = Field(default=None, max_length=255)
    evidence_received_date: date | None = None

    @model_validator(mode="after")
    def _date_range(self) -> SicknessAbsenceCreate:
        if self.last_sick_date and self.last_sick_date < self.first_sick_date:
            raise ValueError("last_sick_date must be on or after first_sick_date")
        return self

    @field_validator("qualifying_weekdays")
    @classmethod
    def _weekdays_are_valid(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        normalized = sorted(set(value))
        if not normalized or any(day < 0 or day > 6 for day in normalized):
            raise ValueError("qualifying_weekdays must contain weekday numbers from 0 to 6")
        return normalized


class SicknessAbsenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    claim_id: UUID
    employee_id: UUID
    first_sick_date: date
    last_sick_date: date | None
    qualifying_weekdays: list[int]
    linked_episode_id: UUID | None
    started_before_2026_04_06: bool
    fit_note_reference: str | None
    evidence_received_date: date | None
    created_at: datetime
    updated_at: datetime


class StatutoryPaymentEligibilityRead(BaseModel):
    claim: StatutoryPaymentClaimRead
    eligible: bool
    reason: str
    evidence: dict[str, Any]


class StatutoryPaymentRejection(BaseModel):
    reason: str = Field(default="Rejected by payroll approver", min_length=1, max_length=500)


class StatutoryPaymentAllocationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    claim_id: UUID
    employee_id: UUID
    pay_run_id: UUID
    pay_run_line_id: UUID | None
    payment_type: str
    payment_period_start: date
    payment_period_end: date
    eligible_days: int
    weeks_paid: Decimal
    weekly_rate: Decimal
    daily_rate: Decimal
    amount: Decimal
    recoverable_amount: Decimal
    compensation_amount: Decimal
    status: str
    rule_version: str
    calculation_evidence: dict[str, Any]
    calculation_hash: str
    created_at: datetime
    updated_at: datetime


class StatutoryPaymentScheduleRead(BaseModel):
    claim_id: UUID
    payment_type: str
    eligible: bool
    reason: str
    weeks: list[dict[str, Any]]
    total_amount: Decimal
    total_recoverable: Decimal
    total_compensation: Decimal
