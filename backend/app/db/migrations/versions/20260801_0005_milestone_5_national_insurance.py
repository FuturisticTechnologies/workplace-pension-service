"""Milestone 5 National Insurance calculations.

Revision ID: 20260801_0005
Revises: 20260701_0004
Create Date: 2026-08-01
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260801_0005"
down_revision: str | None = "20260701_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "national_insurance_tax_year_references",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("tax_year", sa.Integer(), nullable=False),
        sa.Column("region", sa.String(length=10), nullable=False, server_default="uk"),
        sa.Column("lower_earnings_limit", sa.Numeric(14, 2), nullable=False),
        sa.Column("primary_threshold", sa.Numeric(14, 2), nullable=False),
        sa.Column("secondary_threshold", sa.Numeric(14, 2), nullable=False),
        sa.Column("freeport_upper_secondary_threshold", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "investment_zone_upper_secondary_threshold",
            sa.Numeric(14, 2),
            nullable=False,
        ),
        sa.Column("upper_secondary_threshold", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "apprentice_upper_secondary_threshold",
            sa.Numeric(14, 2),
            nullable=False,
        ),
        sa.Column("veterans_upper_secondary_threshold", sa.Numeric(14, 2), nullable=False),
        sa.Column("upper_earnings_limit", sa.Numeric(14, 2), nullable=False),
        sa.Column("employee_main_rate", sa.Numeric(6, 4), nullable=False),
        sa.Column("employee_reduced_rate", sa.Numeric(6, 4), nullable=False),
        sa.Column("employee_deferred_rate", sa.Numeric(6, 4), nullable=False),
        sa.Column("employee_additional_rate", sa.Numeric(6, 4), nullable=False),
        sa.Column("employer_rate", sa.Numeric(6, 4), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "tax_year",
            "region",
            name="uq_national_insurance_references_tax_year_region",
        ),
    )
    op.create_index(
        "ix_national_insurance_references_tax_year",
        "national_insurance_tax_year_references",
        ["tax_year"],
    )
    _seed_2026_ni_reference()

    for column in _employee_columns():
        op.add_column("employees", column)
    for column in _pay_run_columns():
        op.add_column("pay_runs", column)
    for column in _payroll_run_line_columns():
        op.add_column("payroll_run_lines", column)
    op.add_column(
        "payroll_line_items",
        sa.Column("niable", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )


def downgrade() -> None:
    op.drop_column("payroll_line_items", "niable")
    for column in [
        "employer_ni_paid_to_date",
        "employer_ni_due_to_date",
        "employee_ni_paid_to_date",
        "employee_ni_due_to_date",
        "ni_upper_earnings_limit",
        "ni_secondary_threshold",
        "ni_primary_threshold",
        "ni_calculation_basis",
        "employer_ni",
        "employee_ni",
        "niable_pay",
        "ni_category",
    ]:
        op.drop_column("payroll_run_lines", column)
    for column in [
        "employer_payroll_cost",
        "total_employer_ni",
        "total_employee_ni",
    ]:
        op.drop_column("pay_runs", column)
    for column in [
        "director_appointment_date",
        "director_ni_method",
        "is_director",
    ]:
        op.drop_column("employees", column)

    op.drop_index(
        "ix_national_insurance_references_tax_year",
        table_name="national_insurance_tax_year_references",
    )
    op.drop_table("national_insurance_tax_year_references")


def _employee_columns() -> list[sa.Column]:
    return [
        sa.Column(
            "is_director",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "director_ni_method",
            sa.String(length=20),
            nullable=False,
            server_default="annual",
        ),
        sa.Column("director_appointment_date", sa.Date(), nullable=True),
    ]


def _pay_run_columns() -> list[sa.Column]:
    return [
        sa.Column(
            "total_employee_ni",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "total_employer_ni",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "employer_payroll_cost",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
    ]


def _payroll_run_line_columns() -> list[sa.Column]:
    return [
        sa.Column(
            "ni_category",
            sa.String(length=1),
            nullable=False,
            server_default="A",
        ),
        sa.Column(
            "niable_pay",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "employee_ni",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "employer_ni",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "ni_calculation_basis",
            sa.String(length=32),
            nullable=False,
            server_default="period",
        ),
        sa.Column(
            "ni_primary_threshold",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "ni_secondary_threshold",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "ni_upper_earnings_limit",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "employee_ni_due_to_date",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "employee_ni_paid_to_date",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "employer_ni_due_to_date",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "employer_ni_paid_to_date",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
    ]


def _seed_2026_ni_reference() -> None:
    op.execute(
        """
        INSERT INTO national_insurance_tax_year_references (
            tax_year, region, lower_earnings_limit, primary_threshold,
            secondary_threshold, freeport_upper_secondary_threshold,
            investment_zone_upper_secondary_threshold, upper_secondary_threshold,
            apprentice_upper_secondary_threshold, veterans_upper_secondary_threshold,
            upper_earnings_limit, employee_main_rate, employee_reduced_rate,
            employee_deferred_rate, employee_additional_rate, employer_rate,
            effective_from, effective_to, source
        )
        VALUES (
            2026, 'uk', 6708.00, 12570.00, 5000.00, 25000.00, 25000.00,
            50270.00, 50270.00, 50270.00, 50270.00,
            0.0800, 0.0185, 0.0200, 0.0200, 0.1500,
            DATE '2026-04-06', DATE '2027-04-05',
            'GOV.UK 2026 to 2027 Class 1 National Insurance rates and thresholds'
        )
        ON CONFLICT (tax_year, region) DO NOTHING
        """
    )
