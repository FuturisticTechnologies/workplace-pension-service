"""Milestone 7 HMRC RTI EPS, retries and reconciliation.

Revision ID: 20261001_0007
Revises: 20260901_0006
Create Date: 2026-10-01
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261001_0007"
down_revision: str | None = "20260901_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_rti_submissions_tenant_run_type_environment",
        "rti_submissions",
        type_="unique",
    )
    op.alter_column(
        "rti_submissions",
        "pay_run_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )
    op.add_column("rti_submissions", sa.Column("tax_month", sa.Integer(), nullable=True))
    op.add_column("rti_submissions", sa.Column("period_start", sa.Date(), nullable=True))
    op.add_column("rti_submissions", sa.Column("period_end", sa.Date(), nullable=True))
    op.add_column(
        "rti_submissions",
        sa.Column("correction_of_submission_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "rti_submissions",
        sa.Column("retry_after_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "rti_submissions",
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_rti_submissions_correction_of_submission_id",
        "rti_submissions",
        "rti_submissions",
        ["correction_of_submission_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_rti_submissions_tax_month", "rti_submissions", ["tax_month"])
    op.create_index(
        "ix_rti_submissions_correction_of_submission_id",
        "rti_submissions",
        ["correction_of_submission_id"],
    )
    op.create_index(
        "uq_rti_submissions_fps_original",
        "rti_submissions",
        ["tenant_id", "pay_run_id", "submission_type", "environment"],
        unique=True,
        postgresql_where=sa.text(
            "submission_type = 'FPS' AND correction_of_submission_id IS NULL "
            "AND pay_run_id IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_rti_submissions_eps_original",
        "rti_submissions",
        ["tenant_id", "submission_type", "environment", "tax_year", "tax_month"],
        unique=True,
        postgresql_where=sa.text(
            "submission_type = 'EPS' AND correction_of_submission_id IS NULL "
            "AND tax_month IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_rti_submissions_corrections",
        "rti_submissions",
        ["tenant_id", "correction_of_submission_id", "submission_type", "environment"],
        unique=True,
        postgresql_where=sa.text("correction_of_submission_id IS NOT NULL"),
    )

    op.create_table(
        "rti_eps_details",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tax_year", sa.Integer(), nullable=False),
        sa.Column("tax_month", sa.Integer(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column(
            "no_payment_for_period",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("period_of_inactivity_from", sa.Date(), nullable=True),
        sa.Column("period_of_inactivity_to", sa.Date(), nullable=True),
        sa.Column(
            "employment_allowance_claim",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "apprenticeship_levy_due_ytd",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "cis_deductions_suffered_ytd",
            sa.Numeric(14, 2),
            nullable=False,
            server_default="0",
        ),
        sa.Column("smp_recovered_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("smp_compensation_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("spp_recovered_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("spp_compensation_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("sap_recovered_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("sap_compensation_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("shpp_recovered_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("shpp_compensation_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("spbp_recovered_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("spbp_compensation_ytd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["rti_submissions.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("submission_id", name="uq_rti_eps_details_submission_id"),
    )
    op.create_index("ix_rti_eps_details_tenant_id", "rti_eps_details", ["tenant_id"])
    op.create_index("ix_rti_eps_details_submission_id", "rti_eps_details", ["submission_id"])

    op.create_table(
        "rti_retry_jobs",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("attempts_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["rti_submissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_rti_retry_jobs_tenant_id", "rti_retry_jobs", ["tenant_id"])
    op.create_index("ix_rti_retry_jobs_submission_id", "rti_retry_jobs", ["submission_id"])
    op.create_index("ix_rti_retry_jobs_status", "rti_retry_jobs", ["status"])
    op.create_index(
        "ix_rti_retry_jobs_created_by_user_id",
        "rti_retry_jobs",
        ["created_by_user_id"],
    )

    op.create_table(
        "rti_reconciliation_items",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tax_year", sa.Integer(), nullable=False),
        sa.Column("tax_month", sa.Integer(), nullable=True),
        sa.Column("period_number", sa.Integer(), nullable=False),
        sa.Column("item_type", sa.String(length=40), nullable=False, server_default="submission"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("expected_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("hmrc_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("difference_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("hmrc_reference", sa.String(length=120), nullable=True),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("resolution_note", sa.String(length=500), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["rti_submissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resolved_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_rti_reconciliation_items_tenant_id",
        "rti_reconciliation_items",
        ["tenant_id"],
    )
    op.create_index(
        "ix_rti_reconciliation_items_submission_id",
        "rti_reconciliation_items",
        ["submission_id"],
    )
    op.create_index("ix_rti_reconciliation_items_status", "rti_reconciliation_items", ["status"])
    op.create_index(
        "ix_rti_reconciliation_items_resolved_by_user_id",
        "rti_reconciliation_items",
        ["resolved_by_user_id"],
    )

    op.execute(
        """
        UPDATE permissions
        SET description = (
            'Read HMRC RTI readiness, FPS/EPS drafts, retries and reconciliation evidence.'
        )
        WHERE code = 'rti:read'
        """
    )
    op.execute(
        """
        UPDATE permissions
        SET description = 'Create, validate, submit, retry and correct HMRC RTI FPS/EPS returns.'
        WHERE code = 'rti:submit'
        """
    )
    _enable_rls()


def downgrade() -> None:
    for table_name in ["rti_reconciliation_items", "rti_retry_jobs", "rti_eps_details"]:
        op.drop_table(table_name)
    op.drop_index("uq_rti_submissions_corrections", table_name="rti_submissions")
    op.drop_index("uq_rti_submissions_eps_original", table_name="rti_submissions")
    op.drop_index("uq_rti_submissions_fps_original", table_name="rti_submissions")
    op.drop_index("ix_rti_submissions_correction_of_submission_id", table_name="rti_submissions")
    op.drop_index("ix_rti_submissions_tax_month", table_name="rti_submissions")
    op.drop_constraint(
        "fk_rti_submissions_correction_of_submission_id",
        "rti_submissions",
        type_="foreignkey",
    )
    for column_name in [
        "reconciled_at",
        "retry_after_at",
        "correction_of_submission_id",
        "period_end",
        "period_start",
        "tax_month",
    ]:
        op.drop_column("rti_submissions", column_name)
    op.alter_column(
        "rti_submissions",
        "pay_run_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
    op.create_unique_constraint(
        "uq_rti_submissions_tenant_run_type_environment",
        "rti_submissions",
        ["tenant_id", "pay_run_id", "submission_type", "environment"],
    )


def _uuid_pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        server_default=sa.text("gen_random_uuid()"),
        primary_key=True,
    )


def _timestamps() -> list[sa.Column]:
    return [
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
    ]


def _enable_rls() -> None:
    for table_name in [
        "rti_eps_details",
        "rti_retry_jobs",
        "rti_reconciliation_items",
    ]:
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table_name}_tenant_isolation ON {table_name}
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
