"""Milestone 4 PAYE tax code history and calculations.

Revision ID: 20260701_0004
Revises: 20260601_0003
Create Date: 2026-07-01
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260701_0004"
down_revision: str | None = "20260601_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "paye_tax_year_references",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("tax_year", sa.Integer(), nullable=False),
        sa.Column("region", sa.String(length=16), nullable=False, server_default="uk"),
        sa.Column("personal_allowance", sa.Numeric(14, 2), nullable=False),
        sa.Column("basic_rate_limit", sa.Numeric(14, 2), nullable=False),
        sa.Column("higher_rate_limit", sa.Numeric(14, 2), nullable=False),
        sa.Column("basic_rate", sa.Numeric(6, 4), nullable=False),
        sa.Column("higher_rate", sa.Numeric(6, 4), nullable=False),
        sa.Column("additional_rate", sa.Numeric(6, 4), nullable=False),
        sa.Column(
            "emergency_tax_code",
            sa.String(length=10),
            nullable=False,
            server_default="1257L",
        ),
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
        sa.UniqueConstraint("tax_year", "region", name="uq_paye_tax_year_region"),
    )
    op.create_index(
        "ix_paye_tax_year_references_tax_year",
        "paye_tax_year_references",
        ["tax_year"],
    )
    _seed_2026_paye_reference()

    op.create_table(
        "tax_code_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tax_code", sa.String(length=10), nullable=False),
        sa.Column(
            "tax_basis",
            sa.String(length=20),
            nullable=False,
            server_default="cumulative",
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("source", sa.String(length=40), nullable=False, server_default="manual"),
        sa.Column("notice_reference", sa.String(length=80), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column(
            "context",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint(
            "tenant_id",
            "employee_id",
            "effective_from",
            name="uq_tax_code_history_employee_effective_from",
        ),
    )
    op.create_index("ix_tax_code_history_tenant_id", "tax_code_history", ["tenant_id"])
    op.create_index("ix_tax_code_history_employee_id", "tax_code_history", ["employee_id"])
    op.create_index(
        "ix_tax_code_history_created_by_user_id",
        "tax_code_history",
        ["created_by_user_id"],
    )

    op.add_column(
        "pay_runs",
        sa.Column(
            "total_paye_tax",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
    )
    for column in _payroll_run_line_columns():
        op.add_column("payroll_run_lines", column)

    op.execute(
        """
        INSERT INTO tax_code_history (
            tenant_id, employee_id, tax_code, tax_basis, status, source,
            effective_from, context
        )
        SELECT
            tenant_id,
            id,
            tax_code,
            CASE
                WHEN tax_code LIKE '%M1' OR tax_code LIKE '%W1' OR tax_code LIKE '%X'
                THEN 'non_cumulative'
                ELSE 'cumulative'
            END,
            'active',
            'employee_create',
            employment_start_date,
            '{"seeded_from_employee_record": true}'::jsonb
        FROM employees
        ON CONFLICT (tenant_id, employee_id, effective_from) DO NOTHING
        """
    )

    _enable_tenant_rls("tax_code_history", _tenant_policy(), _tenant_policy())


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tax_code_history_tenant_isolation ON tax_code_history")
    op.execute("ALTER TABLE tax_code_history DISABLE ROW LEVEL SECURITY")

    for column in [
        "tax_paid_to_date",
        "tax_due_to_date",
        "tax_allowance",
        "tax_basis",
        "tax_code",
        "paye_tax",
        "taxable_pay",
    ]:
        op.drop_column("payroll_run_lines", column)
    op.drop_column("pay_runs", "total_paye_tax")

    op.drop_index("ix_tax_code_history_created_by_user_id", table_name="tax_code_history")
    op.drop_index("ix_tax_code_history_employee_id", table_name="tax_code_history")
    op.drop_index("ix_tax_code_history_tenant_id", table_name="tax_code_history")
    op.drop_table("tax_code_history")

    op.drop_index(
        "ix_paye_tax_year_references_tax_year",
        table_name="paye_tax_year_references",
    )
    op.drop_table("paye_tax_year_references")


def _payroll_run_line_columns() -> list[sa.Column]:
    return [
        sa.Column(
            "taxable_pay",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "paye_tax",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "tax_code",
            sa.String(length=10),
            nullable=False,
            server_default="1257L",
        ),
        sa.Column(
            "tax_basis",
            sa.String(length=20),
            nullable=False,
            server_default="cumulative",
        ),
        sa.Column(
            "tax_allowance",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "tax_due_to_date",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column(
            "tax_paid_to_date",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0.00",
        ),
    ]


def _seed_2026_paye_reference() -> None:
    op.execute(
        """
        INSERT INTO paye_tax_year_references (
            tax_year, region, personal_allowance, basic_rate_limit,
            higher_rate_limit, basic_rate, higher_rate, additional_rate,
            emergency_tax_code, effective_from, effective_to, source
        )
        VALUES (
            2026, 'uk', 12570.00, 37700.00, 125140.00,
            0.2000, 0.4000, 0.4500, '1257L',
            DATE '2026-04-06', DATE '2027-04-05',
            'GOV.UK 2026 to 2027 Income Tax and PAYE tax-code guidance'
        )
        ON CONFLICT (tax_year, region) DO NOTHING
        """
    )


def _tenant_policy() -> str:
    return _superuser_or(
        "current_setting('app.tenant_id', true) <> '' "
        "AND tenant_id::text = current_setting('app.tenant_id', true)"
    )


def _superuser_or(predicate: str) -> str:
    return f"current_setting('app.is_superuser', true) = 'true' OR ({predicate})"


def _enable_tenant_rls(table: str, using_clause: str, check_clause: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY {table}_tenant_isolation ON {table}
        USING ({using_clause})
        WITH CHECK ({check_clause})
        """
    )
