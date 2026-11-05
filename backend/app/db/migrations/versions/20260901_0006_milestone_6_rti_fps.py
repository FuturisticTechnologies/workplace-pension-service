"""Milestone 6 HMRC RTI FPS integration.

Revision ID: 20260901_0006
Revises: 20260801_0005
Create Date: 2026-09-01
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260901_0006"
down_revision: str | None = "20260801_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "hmrc_connections",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("environment", sa.String(length=20), nullable=False, server_default="sandbox"),
        sa.Column(
            "auth_mode",
            sa.String(length=32),
            nullable=False,
            server_default="transaction_engine",
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="not_configured",
        ),
        sa.Column("sender_id_mask", sa.String(length=64), nullable=True),
        sa.Column("credential_secret_ref", sa.String(length=255), nullable=True),
        sa.Column("vendor_id", sa.String(length=80), nullable=True),
        sa.Column("product_id", sa.String(length=80), nullable=True),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "tenant_id",
            "environment",
            name="uq_hmrc_connections_tenant_environment",
        ),
    )
    op.create_index("ix_hmrc_connections_tenant_id", "hmrc_connections", ["tenant_id"])

    op.create_table(
        "employee_rti_profiles",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=35), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(length=1), nullable=True),
        sa.Column("address_line_1", sa.String(length=100), nullable=True),
        sa.Column("address_line_2", sa.String(length=100), nullable=True),
        sa.Column("city", sa.String(length=80), nullable=True),
        sa.Column("county", sa.String(length=80), nullable=True),
        sa.Column("postcode", sa.String(length=12), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=False, server_default="GB"),
        sa.Column("payroll_id", sa.String(length=35), nullable=False),
        sa.Column("old_payroll_id", sa.String(length=35), nullable=True),
        sa.Column(
            "payroll_id_changed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "irregular_payment_pattern",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("hours_normally_worked", sa.String(length=1), nullable=True),
        sa.Column("starter_declaration", sa.String(length=1), nullable=True),
        sa.Column("workplace_postcode", sa.String(length=12), nullable=True),
        sa.Column("leaving_date", sa.Date(), nullable=True),
        sa.Column(
            "payment_after_leaving",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("employee_id", name="uq_employee_rti_profiles_employee_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "payroll_id",
            name="uq_employee_rti_profiles_tenant_payroll_id",
        ),
    )
    op.create_index(
        "ix_employee_rti_profiles_tenant_id",
        "employee_rti_profiles",
        ["tenant_id"],
    )
    op.create_index(
        "ix_employee_rti_profiles_employee_id",
        "employee_rti_profiles",
        ["employee_id"],
    )

    op.create_table(
        "rti_submissions",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pay_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submission_type", sa.String(length=10), nullable=False, server_default="FPS"),
        sa.Column("environment", sa.String(length=20), nullable=False, server_default="sandbox"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("tax_year", sa.Integer(), nullable=False),
        sa.Column("period_number", sa.Integer(), nullable=False),
        sa.Column("correlation_id", sa.String(length=80), nullable=False),
        sa.Column("conversation_id", sa.String(length=120), nullable=True),
        sa.Column(
            "message_class",
            sa.String(length=80),
            nullable=False,
            server_default="HMRC-PAYE-RTI-FPS",
        ),
        sa.Column("gateway_test", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "final_submission_for_year",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("late_reporting_reason", sa.String(length=1), nullable=True),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("xml_hash", sa.String(length=64), nullable=False),
        sa.Column("irmark", sa.String(length=64), nullable=False),
        sa.Column("redacted_xml_preview", sa.Text(), nullable=False),
        sa.Column("xml_payload", sa.Text(), nullable=False),
        sa.Column(
            "validation_errors",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("hmrc_response_code", sa.String(length=80), nullable=True),
        sa.Column("hmrc_response_message", sa.String(length=500), nullable=True),
        sa.Column("hmrc_correlation_id", sa.String(length=120), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pay_run_id"], ["pay_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint(
            "tenant_id",
            "pay_run_id",
            "submission_type",
            "environment",
            name="uq_rti_submissions_tenant_run_type_environment",
        ),
    )
    op.create_index("ix_rti_submissions_tenant_id", "rti_submissions", ["tenant_id"])
    op.create_index("ix_rti_submissions_pay_run_id", "rti_submissions", ["pay_run_id"])
    op.create_index("ix_rti_submissions_correlation_id", "rti_submissions", ["correlation_id"])
    op.create_index(
        "ix_rti_submissions_created_by_user_id",
        "rti_submissions",
        ["created_by_user_id"],
    )

    op.create_table(
        "rti_submission_attempts",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("endpoint_url", sa.String(length=500), nullable=False),
        sa.Column("request_xml_hash", sa.String(length=64), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("response_code", sa.String(length=80), nullable=True),
        sa.Column("response_message", sa.String(length=500), nullable=True),
        sa.Column("redacted_response_body", sa.Text(), nullable=True),
        sa.Column("error_type", sa.String(length=80), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["rti_submissions.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "submission_id",
            "attempt_number",
            name="uq_rti_submission_attempts_submission_number",
        ),
    )
    op.create_index(
        "ix_rti_submission_attempts_tenant_id",
        "rti_submission_attempts",
        ["tenant_id"],
    )
    op.create_index(
        "ix_rti_submission_attempts_submission_id",
        "rti_submission_attempts",
        ["submission_id"],
    )

    op.create_table(
        "rti_submission_events",
        _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["rti_submissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_rti_submission_events_tenant_id", "rti_submission_events", ["tenant_id"])
    op.create_index(
        "ix_rti_submission_events_submission_id",
        "rti_submission_events",
        ["submission_id"],
    )
    op.create_index("ix_rti_submission_events_event_type", "rti_submission_events", ["event_type"])
    op.create_index(
        "ix_rti_submission_events_created_by_user_id",
        "rti_submission_events",
        ["created_by_user_id"],
    )

    _seed_permissions()
    _enable_rls()
    _protect_append_only_events()


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_prevent_rti_event_mutation ON rti_submission_events")
    op.execute("DROP TRIGGER IF EXISTS trg_prevent_rti_attempt_delete ON rti_submission_attempts")
    op.execute("DROP FUNCTION IF EXISTS prevent_rti_event_mutation()")
    _remove_permissions()
    for table_name in [
        "rti_submission_events",
        "rti_submission_attempts",
        "rti_submissions",
        "employee_rti_profiles",
        "hmrc_connections",
    ]:
        op.drop_table(table_name)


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


def _seed_permissions() -> None:
    op.execute(
        """
        INSERT INTO permissions (id, code, description, created_at, updated_at)
        VALUES
            (gen_random_uuid(), 'rti:read',
             'Read HMRC RTI readiness, FPS drafts and submission evidence.', now(), now()),
            (gen_random_uuid(), 'rti:submit',
             'Create, validate and submit HMRC RTI FPS returns.', now(), now()),
            (gen_random_uuid(), 'hmrc:manage',
             'Configure tenant HMRC gateway connection metadata.', now(), now())
        ON CONFLICT (code) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (id, role_id, permission_id)
        SELECT gen_random_uuid(), roles.id, permissions.id
        FROM roles
        JOIN permissions ON permissions.code IN ('rti:read', 'rti:submit', 'hmrc:manage')
        WHERE roles.code IN ('tenant_owner', 'payroll_admin')
        ON CONFLICT (role_id, permission_id) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (id, role_id, permission_id)
        SELECT gen_random_uuid(), roles.id, permissions.id
        FROM roles
        JOIN permissions ON permissions.code = 'rti:read'
        WHERE roles.code = 'payroll_viewer'
        ON CONFLICT (role_id, permission_id) DO NOTHING
        """
    )


def _remove_permissions() -> None:
    op.execute(
        """
        DELETE FROM role_permissions
        USING permissions
        WHERE role_permissions.permission_id = permissions.id
          AND permissions.code IN ('rti:read', 'rti:submit', 'hmrc:manage')
        """
    )
    op.execute("DELETE FROM permissions WHERE code IN ('rti:read', 'rti:submit', 'hmrc:manage')")


def _enable_rls() -> None:
    for table_name in [
        "hmrc_connections",
        "employee_rti_profiles",
        "rti_submissions",
        "rti_submission_attempts",
        "rti_submission_events",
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


def _protect_append_only_events() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_rti_event_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'RTI audit records are append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_prevent_rti_event_mutation
        BEFORE UPDATE OR DELETE ON rti_submission_events
        FOR EACH ROW EXECUTE FUNCTION prevent_rti_event_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_prevent_rti_attempt_delete
        BEFORE DELETE ON rti_submission_attempts
        FOR EACH ROW EXECUTE FUNCTION prevent_rti_event_mutation()
        """
    )
