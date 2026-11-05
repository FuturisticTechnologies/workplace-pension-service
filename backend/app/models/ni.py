"""Milestone 5 National Insurance reference models."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPkMixin


class NationalInsuranceTaxYearReference(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "national_insurance_tax_year_references"
    __table_args__ = (
        UniqueConstraint(
            "tax_year",
            "region",
            name="uq_national_insurance_references_tax_year_region",
        ),
    )

    tax_year: Mapped[int] = mapped_column(Integer, nullable=False)
    region: Mapped[str] = mapped_column(String(10), nullable=False, default="uk")
    lower_earnings_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    primary_threshold: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    secondary_threshold: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    freeport_upper_secondary_threshold: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    investment_zone_upper_secondary_threshold: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    upper_secondary_threshold: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    apprentice_upper_secondary_threshold: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    veterans_upper_secondary_threshold: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    upper_earnings_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    employee_main_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    employee_reduced_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    employee_deferred_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    employee_additional_rate: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), nullable=False
    )
    employer_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
