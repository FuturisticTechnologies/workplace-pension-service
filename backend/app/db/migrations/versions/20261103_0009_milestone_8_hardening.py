"""Milestone 8 tax-year and statutory recovery policy hardening.

Revision ID: 20261103_0009
Revises: 20261101_0008
Create Date: 2026-11-03
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261103_0009"
down_revision: str | None = "20261101_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Rates are global reference data rather than tenant-owned rows. Still
    # require an established tenant context before exposing them through the
    # database so direct connections cannot bypass the application boundary.
    op.execute("ALTER TABLE statutory_payment_rate_references ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE statutory_payment_rate_references FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY statutory_payment_rates_context_policy
        ON statutory_payment_rate_references
        USING (
            current_setting('app.is_superuser', true) = 'true'
            OR nullif(current_setting('app.tenant_id', true), '') IS NOT NULL
        )
        """
    )
    op.add_column(
        "tenants",
        sa.Column(
            "small_employer_relief_claimed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "statutory_payment_claims",
        sa.Column("tax_year", sa.Integer(), nullable=False, server_default="2026"),
    )
    op.add_column(
        "statutory_payment_claims",
        sa.Column(
            "replaces_contract_pay",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.create_index(
        "ix_statutory_payment_claims_tax_year",
        "statutory_payment_claims",
        ["tax_year"],
    )
    op.execute(
        sa.text(
            """
            UPDATE statutory_payment_rate_references
            SET effective_from = '2026-04-05'
            WHERE tax_year = 2026
              AND payment_type = 'SMP'
              AND effective_from = '2026-04-06'
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE statutory_payment_rate_references
            SET earnings_threshold = 129.00
            WHERE tax_year = 2026
              AND payment_type = 'SPP'
              AND earnings_threshold = 0.00
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE statutory_payment_rate_references
            SET compensation_percentage = 0.09
            WHERE tax_year = 2026
              AND payment_type IN ('SMP', 'SPP')
              AND compensation_percentage = 0.17
            """
        )
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS statutory_payment_rates_context_policy "
        "ON statutory_payment_rate_references"
    )
    op.execute("ALTER TABLE statutory_payment_rate_references NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE statutory_payment_rate_references DISABLE ROW LEVEL SECURITY")
    op.execute(
        sa.text(
            """
            UPDATE statutory_payment_rate_references
            SET effective_from = '2026-04-06'
            WHERE tax_year = 2026
              AND payment_type = 'SMP'
              AND effective_from = '2026-04-05'
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE statutory_payment_rate_references
            SET compensation_percentage = 0.17
            WHERE tax_year = 2026
              AND payment_type IN ('SMP', 'SPP')
              AND compensation_percentage = 0.09
            """
        )
    )
    op.drop_index(
        "ix_statutory_payment_claims_tax_year",
        table_name="statutory_payment_claims",
    )
    op.drop_column("statutory_payment_claims", "tax_year")
    op.drop_column("statutory_payment_claims", "replaces_contract_pay")
    op.drop_column("tenants", "small_employer_relief_claimed")
