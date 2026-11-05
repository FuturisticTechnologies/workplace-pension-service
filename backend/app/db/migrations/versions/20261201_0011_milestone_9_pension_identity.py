"""Milestone 9 pension auto-enrolment and privileged authentication."""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261201_0011"
down_revision: str | None = "20261104_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("date_of_birth", sa.Date(), nullable=True))
    op.add_column("employees", sa.Column("ordinarily_works_in_uk", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.add_column("users", sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("pay_runs", sa.Column("total_employee_pension", sa.Numeric(14, 2), nullable=False, server_default="0.00"))
    op.add_column("pay_runs", sa.Column("total_employer_pension", sa.Numeric(14, 2), nullable=False, server_default="0.00"))
    op.add_column("payroll_run_lines", sa.Column("qualifying_earnings", sa.Numeric(14, 2), nullable=False, server_default="0.00"))
    op.add_column("payroll_run_lines", sa.Column("employee_pension", sa.Numeric(14, 2), nullable=False, server_default="0.00"))
    op.add_column("payroll_run_lines", sa.Column("employer_pension", sa.Numeric(14, 2), nullable=False, server_default="0.00"))
    op.add_column("payroll_run_lines", sa.Column("pension_scheme_id", postgresql.UUID(as_uuid=True), nullable=True))

    op.create_table(
        "pension_rate_references", _uuid_pk(),
        sa.Column("tax_year", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=False),
        sa.Column("annual_earnings_trigger", sa.Numeric(14, 2), nullable=False),
        sa.Column("annual_lower_qualifying_earnings", sa.Numeric(14, 2), nullable=False),
        sa.Column("annual_upper_qualifying_earnings", sa.Numeric(14, 2), nullable=False),
        sa.Column("period_thresholds", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("minimum_total_rate", sa.Numeric(7, 4), nullable=False),
        sa.Column("minimum_employer_rate", sa.Numeric(7, 4), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("rule_version", sa.String(40), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("tax_year", "rule_version", name="uq_pension_rate_tax_year_version"),
    )
    op.create_table(
        "pension_schemes", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider_code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("scheme_reference", sa.String(120), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("contribution_basis", sa.String(32), nullable=False, server_default="qualifying_earnings"),
        sa.Column("tax_relief_method", sa.String(32), nullable=False, server_default="net_pay"),
        sa.Column("employee_rate", sa.Numeric(7, 4), nullable=False, server_default="0.0500"),
        sa.Column("employer_rate", sa.Numeric(7, 4), nullable=False, server_default="0.0300"),
        sa.Column("credential_secret_ref", sa.String(255)),
        sa.Column("sandbox", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("settings", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True)),
        *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("tenant_id", "scheme_reference", name="uq_pension_scheme_tenant_reference"),
    )
    op.create_foreign_key("fk_payroll_run_lines_pension_scheme", "payroll_run_lines", "pension_schemes", ["pension_scheme_id"], ["id"], ondelete="SET NULL")
    op.create_table(
        "pension_memberships", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("enrolment_date", sa.Date(), nullable=False),
        sa.Column("opt_out_deadline", sa.Date()), sa.Column("opt_out_date", sa.Date()),
        sa.Column("provider_member_reference", sa.String(120)),
        sa.Column("employee_rate", sa.Numeric(7, 4), nullable=False),
        sa.Column("employer_rate", sa.Numeric(7, 4), nullable=False),
        sa.Column("last_reenrolment_date", sa.Date()),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True)), *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scheme_id"], ["pension_schemes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("tenant_id", "employee_id", "scheme_id", name="uq_pension_membership_employee_scheme"),
    )
    op.create_table(
        "pension_assessments", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pay_period_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assessment_date", sa.Date(), nullable=False),
        sa.Column("worker_category", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("trigger_met", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("qualifying_earnings", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("rule_version", sa.String(40), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False, server_default="{}"), *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pay_period_id"], ["pay_periods.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("tenant_id", "employee_id", "pay_period_id", name="uq_pension_assessment_employee_period"),
    )
    op.create_table(
        "pension_postponements", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("deferral_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("notice_sent_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True)), *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scheme_id"], ["pension_schemes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("tenant_id", "employee_id", "deferral_date", name="uq_pension_postponement_employee_deferral"),
    )
    op.create_table(
        "pension_contributions", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pay_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pay_run_line_id", postgresql.UUID(as_uuid=True)),
        sa.Column("qualifying_earnings", sa.Numeric(14, 2), nullable=False),
        sa.Column("employee_rate", sa.Numeric(7, 4), nullable=False),
        sa.Column("employer_rate", sa.Numeric(7, 4), nullable=False),
        sa.Column("employee_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("employer_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="calculated"),
        sa.Column("rule_version", sa.String(40), nullable=False),
        sa.Column("calculation_hash", sa.String(64), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False, server_default="{}"), *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scheme_id"], ["pension_schemes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["pay_run_id"], ["pay_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pay_run_line_id"], ["payroll_run_lines.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("tenant_id", "employee_id", "pay_run_id", "scheme_id", name="uq_pension_contribution_run_employee_scheme"),
    )
    op.create_table(
        "pension_submission_batches", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pay_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("idempotency_key", sa.String(120), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("provider_reference", sa.String(120)),
        sa.Column("response_evidence", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True)), *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scheme_id"], ["pension_schemes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["pay_run_id"], ["pay_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("tenant_id", "scheme_id", "idempotency_key", name="uq_pension_batch_idempotency"),
    )
    op.create_table(
        "pension_submission_events", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["batch_id"], ["pension_submission_batches.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "oidc_providers", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(64), nullable=False), sa.Column("issuer", sa.String(500), nullable=False),
        sa.Column("client_id", sa.String(255), nullable=False), sa.Column("client_secret_ref", sa.String(255)),
        sa.Column("scopes", sa.String(255), nullable=False, server_default="openid profile email"),
        sa.Column("authorization_endpoint", sa.String(500)), sa.Column("token_endpoint", sa.String(500)),
        sa.Column("jwks_uri", sa.String(500)), sa.Column("userinfo_endpoint", sa.String(500)),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("auto_provision", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("required_for_privileged", sa.Boolean(), nullable=False, server_default=sa.text("false")), *_timestamps(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("tenant_id", "issuer", name="uq_oidc_provider_tenant_issuer"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_oidc_provider_tenant_code"),
    )
    op.create_table(
        "external_identities", _uuid_pk(),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False), sa.Column("email_claim", sa.String(255)), sa.Column("last_login_at", sa.DateTime(timezone=True)), *_timestamps(),
        sa.ForeignKeyConstraint(["provider_id"], ["oidc_providers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("provider_id", "subject", name="uq_external_identity_provider_subject"),
    )
    op.create_table(
        "oidc_login_states", _uuid_pk(),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("nonce", sa.String(255), nullable=False),
        sa.Column("code_verifier_ciphertext", sa.String(1024), nullable=False),
        sa.Column("redirect_uri", sa.String(500), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["provider_id"], ["oidc_providers.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("state_hash", name="uq_oidc_login_state_hash"),
    )
    op.create_table(
        "mfa_credentials", _uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("method", sa.String(24), nullable=False, server_default="totp"),
        sa.Column("secret_ciphertext", sa.String(1024), nullable=False), sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("verified_at", sa.DateTime(timezone=True)), sa.Column("last_used_at", sa.DateTime(timezone=True)), *_timestamps(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "method", name="uq_mfa_credential_user_method"),
    )
    op.create_table(
        "mfa_recovery_codes", _uuid_pk(),
        sa.Column("credential_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("code_hash", sa.String(128), nullable=False), sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["credential_id"], ["mfa_credentials.id"], ondelete="CASCADE"),
    )

    # Keep the JSON seed renderable in both online and Alembic offline modes.
    op.execute(
        """
        INSERT INTO pension_rate_references (
            tax_year, effective_from, effective_to,
            annual_earnings_trigger, annual_lower_qualifying_earnings,
            annual_upper_qualifying_earnings, period_thresholds,
            minimum_total_rate, minimum_employer_rate, source_reference, rule_version
        ) VALUES (
            2026, DATE '2026-04-06', DATE '2027-04-05',
            10000.00, 6240.00, 50270.00,
            '{"weekly":{"trigger":"192.00","lower":"120.00","upper":"967.00"},"fortnightly":{"trigger":"384.00","lower":"240.00","upper":"1934.00"},"four_weekly":{"trigger":"768.00","lower":"480.00","upper":"3867.00"},"monthly":{"trigger":"833.00","lower":"520.00","upper":"4189.00"}}'::json,
            0.0800, 0.0300,
            'The Pensions Regulator automatic enrolment thresholds 2026/27',
            'm9-2026-27-v1'
        )
        """
    )
    for table in ["pension_schemes", "pension_memberships", "pension_assessments", "pension_postponements", "pension_contributions", "pension_submission_batches", "pension_submission_events", "oidc_providers", "oidc_login_states"]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_tenant_isolation ON {table}
            USING (current_setting('app.is_superuser', true) = 'true' OR tenant_id::text = current_setting('app.tenant_id', true))
            WITH CHECK (current_setting('app.is_superuser', true) = 'true' OR tenant_id::text = current_setting('app.tenant_id', true))""")


def downgrade() -> None:
    op.drop_constraint("fk_payroll_run_lines_pension_scheme", "payroll_run_lines", type_="foreignkey")
    for table in ["mfa_recovery_codes", "mfa_credentials", "oidc_login_states", "external_identities", "oidc_providers", "pension_submission_events", "pension_submission_batches", "pension_contributions", "pension_postponements", "pension_assessments", "pension_memberships", "pension_schemes", "pension_rate_references"]:
        op.drop_table(table)
    for table, columns in [("payroll_run_lines", ["pension_scheme_id", "employer_pension", "employee_pension", "qualifying_earnings"]), ("pay_runs", ["total_employer_pension", "total_employee_pension"]), ("users", ["mfa_enabled"]), ("employees", ["ordinarily_works_in_uk", "date_of_birth"])] :
        for column in columns:
            op.drop_column(table, column)


def _uuid_pk() -> sa.Column:
    return sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True)


def _timestamps() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()"))]
