"""Statutory pension worker notices."""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261205_0015"
down_revision: str | None = "20261204_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pension_notices",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("notice_type", sa.String(32), nullable=False),
        sa.Column("worker_category", sa.String(32), nullable=False),
        sa.Column("trigger_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("issued_at", sa.DateTime(timezone=True)),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("body", sa.String(2000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("tenant_id", "employee_id", "notice_type", "trigger_date", name="uq_pension_notice_employee_type_date"),
    )
    for column in ("tenant_id", "employee_id", "due_date"):
        op.create_index(f"ix_pension_notices_{column}", "pension_notices", [column])
    op.execute("ALTER TABLE pension_notices ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pension_notices FORCE ROW LEVEL SECURITY")
    op.execute(
        """CREATE POLICY pension_notices_tenant_isolation ON pension_notices
        USING (current_setting('app.is_superuser', true) = 'true' OR tenant_id::text = current_setting('app.tenant_id', true))
        WITH CHECK (current_setting('app.is_superuser', true) = 'true' OR tenant_id::text = current_setting('app.tenant_id', true))"""
    )


def downgrade() -> None:
    op.drop_table("pension_notices")
