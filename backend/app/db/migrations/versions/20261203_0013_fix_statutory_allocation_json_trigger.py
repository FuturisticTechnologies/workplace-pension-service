"""Make the statutory allocation immutability trigger PostgreSQL-safe."""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "20261203_0013"
down_revision: str | None = "20261202_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # PostgreSQL json has no equality operator. Compare the evidence as jsonb
    # so IS DISTINCT FROM remains usable in the immutability trigger.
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
               OR OLD.calculation_evidence::jsonb IS DISTINCT FROM NEW.calculation_evidence::jsonb
               OR OLD.calculation_hash IS DISTINCT FROM NEW.calculation_hash
            THEN
                RAISE EXCEPTION 'Statutory payment allocations are immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )


def downgrade() -> None:
    # Keep the prior trigger function available for downgrade compatibility.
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
               OR OLD.amount IS DISTINCT FROM NEW.amount
               OR OLD.recoverable_amount IS DISTINCT FROM NEW.recoverable_amount
               OR OLD.compensation_amount IS DISTINCT FROM NEW.compensation_amount
               OR OLD.status IS DISTINCT FROM NEW.status
               OR OLD.rule_version IS DISTINCT FROM NEW.rule_version
               OR OLD.calculation_evidence::jsonb IS DISTINCT FROM NEW.calculation_evidence::jsonb
               OR OLD.calculation_hash IS DISTINCT FROM NEW.calculation_hash
            THEN
                RAISE EXCEPTION 'Statutory payment allocations are immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
