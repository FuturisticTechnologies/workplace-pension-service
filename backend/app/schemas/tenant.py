"""Tenant request/response schemas."""
from __future__ import annotations

import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.payroll_framework import PAY_FREQUENCY_CODES

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class TenantBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    legal_name: str = Field(min_length=1, max_length=255)
    slug: str = Field(min_length=3, max_length=80)
    company_registration_number: str | None = Field(default=None, max_length=32)
    paye_reference: str | None = Field(default=None, max_length=32)
    accounts_office_reference: str | None = Field(default=None, max_length=32)
    default_pay_frequency: str = "monthly"
    small_employer_relief_claimed: bool = False
    status: str = Field(default="active", max_length=20)

    @field_validator("slug", mode="before")
    @classmethod
    def _normalize_slug(cls, v: str) -> str:
        if not isinstance(v, str):
            raise TypeError("Slug must be a string")
        cleaned = v.strip().lower()
        if not _SLUG_RE.fullmatch(cleaned):
            raise ValueError("Slug must contain lowercase letters, numbers and hyphens")
        return cleaned

    @field_validator("default_pay_frequency")
    @classmethod
    def _valid_pay_frequency(cls, v: str) -> str:
        if v not in PAY_FREQUENCY_CODES:
            raise ValueError("Unsupported pay frequency")
        return v


class TenantCreate(TenantBase):
    pass


class TenantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    legal_name: str | None = Field(default=None, min_length=1, max_length=255)
    slug: str | None = Field(default=None, min_length=3, max_length=80)
    company_registration_number: str | None = Field(default=None, max_length=32)
    paye_reference: str | None = Field(default=None, max_length=32)
    accounts_office_reference: str | None = Field(default=None, max_length=32)
    default_pay_frequency: str | None = None
    small_employer_relief_claimed: bool | None = None
    status: str | None = Field(default=None, max_length=20)

    @field_validator("slug", mode="before")
    @classmethod
    def _normalize_optional_slug(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise TypeError("Slug must be a string")
        cleaned = v.strip().lower()
        if not _SLUG_RE.fullmatch(cleaned):
            raise ValueError("Slug must contain lowercase letters, numbers and hyphens")
        return cleaned

    @field_validator("default_pay_frequency")
    @classmethod
    def _valid_optional_pay_frequency(cls, v: str | None) -> str | None:
        if v is not None and v not in PAY_FREQUENCY_CODES:
            raise ValueError("Unsupported pay frequency")
        return v

    @model_validator(mode="after")
    def _validate_patch(self) -> TenantUpdate:
        if not self.model_fields_set:
            raise ValueError("At least one tenant field must be supplied")
        non_nullable = {
            "name",
            "legal_name",
            "slug",
            "default_pay_frequency",
            "small_employer_relief_claimed",
            "status",
        }
        invalid = sorted(
            field
            for field in non_nullable & self.model_fields_set
            if getattr(self, field) is None
        )
        if invalid:
            raise ValueError(f"Tenant fields cannot be null: {', '.join(invalid)}")
        return self


class TenantRead(TenantBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    updated_at: datetime
