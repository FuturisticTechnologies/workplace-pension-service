"""Milestone 8 statutory payments and absence evidence.

Revision ID: 20261101_0008
Revises: 20261001_0007
Create Date: 2026-11-01
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261101_0008"
down_revision: str | None = "20261001_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "statutory_payment_rate_references",
        _uuid_pk(),
        sa.Column("tax_year", sa.Integer(), nullable=False),
        sa.Column("payment_type", sa.String(3), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=False),
        sa.Column("standard_weekly_rate", sa.Numeric(10, 2), nullable=False),
        sa.Column("earnings_percentage", sa.Numeric(7, 4), nullable=False, server_default="0.80"),
        sa.Column("earnings_threshold", sa.Numeric(10, 2), nullable=False, server_default="0.00"),
        sa.Column("max_weeks", sa.Integer(), nullable=False, server_default="39"),
        sa.Column("recovery_percentage", sa.Numeric(7, 4), nullable=False, server_default="0.92"),
        sa.Column("compensation_percentage", sa.Numeric(7, 4), nullable=False, server_default="0.00"),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("rule_version", sa.String(40), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("tax_year", "payment_type", name="uq_statutory_rates_tax_year_payment_type"),
    )
    op.create_table(
        "statutory_payment_claims",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payment_type", sa.String(3), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("claim_start_date", sa.Date(), nullable=False),
        sa.Column("claim_end_date", sa.Date()),
        sa.Column("due_date", sa.Date()),
        sa.Column("event_date", sa.Date()),
        sa.Column("intended_start_date", sa.Date()),
        sa.Column("qualifying_week", sa.Date()),
        sa.Column("requested_weeks", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("relationship_type", sa.String(40)),
        sa.Column("qualifying_weekdays", sa.JSON(), nullable=False, server_default="[0, 1, 2, 3, 4]"),
        sa.Column("evidence_reference", sa.String(255)),
        sa.Column("no_evidence_required", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("eligibility_result", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("eligibility_reason", sa.String(500)),
        sa.Column("rule_version", sa.String(40), nullable=False, server_default="m8-2026-27-v1"),
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True)),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True)),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint(
            "tenant_id", "employee_id", "payment_type", "claim_start_date",
            name="uq_statutory_claim_employee_start_type",
        ),
    )
    op.create_table(
        "sickness_absence_episodes",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("first_sick_date", sa.Date(), nullable=False),
        sa.Column("last_sick_date", sa.Date()),
        sa.Column("qualifying_weekdays", sa.JSON(), nullable=False, server_default="[0, 1, 2, 3, 4]"),
        sa.Column("linked_episode_id", postgresql.UUID(as_uuid=True)),
        sa.Column("started_before_2026_04_06", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("fit_note_reference", sa.String(255)),
        sa.Column("evidence_received_date", sa.Date()),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["claim_id"], ["statutory_payment_claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["linked_episode_id"], ["sickness_absence_episodes.id"], ondelete="SET NULL"),
    )
    op.create_table(
        "statutory_payment_allocations",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pay_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pay_run_line_id", postgresql.UUID(as_uuid=True)),
        sa.Column("payment_type", sa.String(3), nullable=False),
        sa.Column("payment_period_start", sa.Date(), nullable=False),
        sa.Column("payment_period_end", sa.Date(), nullable=False),
        sa.Column("eligible_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("weeks_paid", sa.Numeric(8, 4), nullable=False, server_default="0"),
        sa.Column("weekly_rate", sa.Numeric(10, 2), nullable=False),
        sa.Column("daily_rate", sa.Numeric(10, 4), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("recoverable_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("compensation_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("status", sa.String(20), nullable=False, server_default="allocated"),
        sa.Column("rule_version", sa.String(40), nullable=False),
        sa.Column("calculation_evidence", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("calculation_hash", sa.String(64), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["claim_id"], ["statutory_payment_claims.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pay_run_id"], ["pay_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pay_run_line_id"], ["payroll_run_lines.id"], ondelete="SET NULL"),
        sa.UniqueConstraint(
            "claim_id", "pay_run_id", "payment_period_start",
            name="uq_statutory_allocations_claim_run_period",
        ),
    )
    rate_table = sa.table(
        "statutory_payment_rate_references",
        sa.column("tax_year", sa.Integer()),
        sa.column("payment_type", sa.String(3)),
        sa.column("effective_from", sa.Date()),
        sa.column("effective_to", sa.Date()),
        sa.column("standard_weekly_rate", sa.Numeric(10, 2)),
        sa.column("earnings_percentage", sa.Numeric(7, 4)),
        sa.column("earnings_threshold", sa.Numeric(10, 2)),
        sa.column("max_weeks", sa.Integer()),
        sa.column("recovery_percentage", sa.Numeric(7, 4)),
        sa.column("compensation_percentage", sa.Numeric(7, 4)),
        sa.column("source_reference", sa.String(500)),
        sa.column("rule_version", sa.String(40)),
    )
    op.bulk_insert(
        rate_table,
        [
            {
                "tax_year": 2026,
                "payment_type": "SSP",
                "effective_from": date(2026, 4, 6),
                "effective_to": date(2027, 4, 5),
                "standard_weekly_rate": 123.25,
                "earnings_percentage": 0.80,
                "earnings_threshold": 0.00,
                "max_weeks": 28,
                "recovery_percentage": 0.00,
                "compensation_percentage": 0.00,
                "source_reference": "GOV.UK rates and thresholds for employers 2026 to 2027",
                "rule_version": "m8-2026-27-v1",
            },
            {
                "tax_year": 2026,
                "payment_type": "SMP",
                "effective_from": date(2026, 4, 5),
                "effective_to": date(2027, 4, 5),
                "standard_weekly_rate": 194.32,
                "earnings_percentage": 0.90,
                "earnings_threshold": 129.00,
                "max_weeks": 39,
                "recovery_percentage": 0.92,
                "compensation_percentage": 0.09,
                "source_reference": "GOV.UK rates and thresholds for employers 2026 to 2027",
                "rule_version": "m8-2026-27-v1",
            },
            {
                "tax_year": 2026,
                "payment_type": "SPP",
                "effective_from": date(2026, 4, 6),
                "effective_to": date(2027, 4, 5),
                "standard_weekly_rate": 194.32,
                "earnings_percentage": 0.90,
                "earnings_threshold": 129.00,
                "max_weeks": 2,
                "recovery_percentage": 0.92,
                "compensation_percentage": 0.09,
                "source_reference": "GOV.UK rates and thresholds for employers 2026 to 2027",
                "rule_version": "m8-2026-27-v1",
            },
        ],
    )
    for table in [
        "statutory_payment_claims",
        "sickness_absence_episodes",
        "statutory_payment_allocations",
    ]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
            USING (
                current_setting('app.is_superuser', true) = 'true'
                OR tenant_id::text = current_setting('app.tenant_id', true)
            )
            WITH CHECK (
                current_setting('app.is_superuser', true) = 'true'
                OR tenant_id::text = current_setting('app.tenant_id', true)
            )
            """
        )


def downgrade() -> None:
    for table in [
        "statutory_payment_allocations",
        "sickness_absence_episodes",
        "statutory_payment_claims",
        "statutory_payment_rate_references",
    ]:
        op.drop_table(table)


def _uuid_pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        server_default=sa.text("gen_random_uuid()"),
        primary_key=True,
    )


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    ]
