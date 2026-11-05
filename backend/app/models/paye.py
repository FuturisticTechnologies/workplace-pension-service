"""Milestone 4 PAYE reference and tax-code history models."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Date, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPkMixin


class PayeTaxYearReference(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "paye_tax_year_references"
    __table_args__ = (
        UniqueConstraint("tax_year", "region", name="uq_paye_tax_year_region"),
    )

    tax_year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(16), nullable=False, default="uk")
    personal_allowance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    basic_rate_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    higher_rate_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    basic_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    higher_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    additional_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    emergency_tax_code: Mapped[str] = mapped_column(
        String(10), nullable=False, default="1257L"
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)


class TaxCodeHistory(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "tax_code_history"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "employee_id",
            "effective_from",
            name="uq_tax_code_history_employee_effective_from",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tax_code: Mapped[str] = mapped_column(String(10), nullable=False)
    tax_basis: Mapped[str] = mapped_column(
        String(20), nullable=False, default="cumulative"
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="manual")
    notice_reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    context: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
