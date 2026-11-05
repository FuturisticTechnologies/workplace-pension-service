"""PAYE tax-code history schemas for Milestone 4."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.paye import (
    TAX_BASIS_CUMULATIVE,
    TAX_BASIS_NON_CUMULATIVE,
    infer_tax_basis,
    normalize_tax_code,
)

TaxBasis = Literal["cumulative", "non_cumulative"]
TaxCodeSource = Literal["manual", "hmrc_notice", "employee_create", "p45", "p46"]


class TaxCodeHistoryCreate(BaseModel):
    tenant_id: UUID | None = None
    employee_id: UUID
    tax_code: str = Field(min_length=2, max_length=10)
    tax_basis: TaxBasis | None = None
    source: TaxCodeSource = "manual"
    notice_reference: str | None = Field(default=None, max_length=80)
    effective_from: date

    @field_validator("tax_code", mode="before")
    @classmethod
    def _normalize_tax_code(cls, value: str) -> str:
        return normalize_tax_code(value)

    @model_validator(mode="after")
    def _infer_basis_when_omitted(self) -> TaxCodeHistoryCreate:
        if self.tax_basis is None:
            self.tax_basis = infer_tax_basis(self.tax_code)
        if self.tax_basis not in {TAX_BASIS_CUMULATIVE, TAX_BASIS_NON_CUMULATIVE}:
            raise ValueError("Unsupported tax basis")
        return self


class TaxCodeHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    employee_id: UUID
    tax_code: str
    tax_basis: TaxBasis
    status: str
    source: str
    notice_reference: str | None
    effective_from: date
    effective_to: date | None
    created_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime
