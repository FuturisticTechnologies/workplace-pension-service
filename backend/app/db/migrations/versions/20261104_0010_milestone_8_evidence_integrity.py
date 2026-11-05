"""Milestone 8 evidence linkage, rate versioning and allocation immutability.

Revision ID: 20261104_0010
Revises: 20261103_0009
Create Date: 2026-11-04
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261104_0010"
down_revision: str | None = "20261103_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "payroll_line_items",
        sa.Column("statutory_allocation_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_payroll_line_items_statutory_allocation",
        "payroll_line_items",
        "statutory_payment_allocations",
        ["statutory_allocation_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_payroll_line_items_statutory_allocation",
        "payroll_line_items",
        ["statutory_allocation_id"],
    )

    op.drop_constraint(
        "uq_statutory_rates_tax_year_payment_type",
        "statutory_payment_rate_references",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_statutory_rates_tax_year_payment_type",
        "statutory_payment_rate_references",
        ["tax_year", "payment_type", "effective_from", "rule_version"],
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_statutory_allocation_mutation()
        RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Statutory payment allocations are immutable';
            END IF;
            IF OLD.pay_run_line_id IS NOT NULL
               OR NEW.pay_run_line_id IS NULL
               OR OLD.tenant_id IS DISTINCT FROM NEW.tenant_id
               OR OLD.claim_id IS DISTINCT FROM NEW.claim_id
               OR OLD.employee_id IS DISTINCT FROM NEW.employee_id
               OR OLD.pay_run_id IS DISTINCT FROM NEW.pay_run_id
               OR OLD.payment_type IS DISTINCT FROM NEW.payment_type
               OR OLD.payment_period_start IS DISTINCT FROM NEW.payment_period_start
               OR OLD.payment_period_end IS DISTINCT FROM NEW.payment_period_end
               OR OLD.eligible_days IS DISTINCT FROM NEW.eligible_days
               OR OLD.weeks_paid IS DISTINCT FROM NEW.weeks_paid
               OR OLD.weekly_rate IS DISTINCT FROM NEW.weekly_rate
               OR OLD.daily_rate IS DISTINCT FROM NEW.daily_rate
               OR OLD.amount IS DISTINCT FROM NEW.amount
               OR OLD.recoverable_amount IS DISTINCT FROM NEW.recoverable_amount
               OR OLD.compensation_amount IS DISTINCT FROM NEW.compensation_amount
               OR OLD.status IS DISTINCT FROM NEW.status
               OR OLD.rule_version IS DISTINCT FROM NEW.rule_version
               OR OLD.calculation_evidence IS DISTINCT FROM NEW.calculation_evidence
               OR OLD.calculation_hash IS DISTINCT FROM NEW.calculation_hash
            THEN
                RAISE EXCEPTION 'Statutory payment allocations are immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER statutory_payment_allocations_immutable
        BEFORE UPDATE OR DELETE ON statutory_payment_allocations
        FOR EACH ROW EXECUTE FUNCTION prevent_statutory_allocation_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS statutory_payment_allocations_immutable "
        "ON statutory_payment_allocations"
    )
    op.execute("DROP FUNCTION IF EXISTS prevent_statutory_allocation_mutation()")
    op.drop_constraint(
        "uq_statutory_rates_tax_year_payment_type",
        "statutory_payment_rate_references",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_statutory_rates_tax_year_payment_type",
        "statutory_payment_rate_references",
        ["tax_year", "payment_type"],
    )
    op.drop_constraint(
        "uq_payroll_line_items_statutory_allocation",
        "payroll_line_items",
        type_="unique",
    )
    op.drop_constraint(
        "fk_payroll_line_items_statutory_allocation",
        "payroll_line_items",
        type_="foreignkey",
    )
    op.drop_column("payroll_line_items", "statutory_allocation_id")
