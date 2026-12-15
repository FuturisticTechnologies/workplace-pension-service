"""Pension opt-out refunds."""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261204_0014"
down_revision: str | None = "20261203_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pension_refunds",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("employer_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("pay_run_id", postgresql.UUID(as_uuid=True)),
        sa.Column("pay_run_line_id", postgresql.UUID(as_uuid=True)),
        sa.Column("evidence", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["membership_id"], ["pension_memberships.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scheme_id"], ["pension_schemes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["pay_run_id"], ["pay_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["pay_run_line_id"], ["payroll_run_lines.id"], ondelete="SET NULL"),
    )
    for column in ("tenant_id", "employee_id", "membership_id", "scheme_id", "pay_run_id"):
        op.create_index(f"ix_pension_refunds_{column}", "pension_refunds", [column])
    op.execute("ALTER TABLE pension_refunds ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pension_refunds FORCE ROW LEVEL SECURITY")
    op.execute(
        """CREATE POLICY pension_refunds_tenant_isolation ON pension_refunds
        USING (current_setting('app.is_superuser', true) = 'true' OR tenant_id::text = current_setting('app.tenant_id', true))
        WITH CHECK (current_setting('app.is_superuser', true) = 'true' OR tenant_id::text = current_setting('app.tenant_id', true))"""
    )


def downgrade() -> None:
    op.drop_table("pension_refunds")
