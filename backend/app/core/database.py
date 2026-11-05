"""Async database engine, session factory and FastAPI dependency."""
from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings
from app.models.base import Base
from app.models.user import User

settings = get_settings()

is_sqlite = settings.database_url.startswith("sqlite")

engine_kwargs: dict[str, object] = {
    "echo": settings.app_debug,
    "future": True,
}
if is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    engine_kwargs.update(
        {
            "pool_pre_ping": True,
            "pool_size": 10,
            "max_overflow": 20,
        }
    )

engine = create_async_engine(settings.database_url, **engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency that yields a scoped async session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await clear_tenant_context(session)
            await session.close()


async def set_tenant_context(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    is_superuser: bool = False,
) -> None:
    """Set the Postgres tenant context used by row-level security policies."""
    if is_sqlite:
        return
    await session.execute(
        text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )
    await session.execute(
        text("SELECT set_config('app.is_superuser', :is_superuser, true)"),
        {"is_superuser": "true" if is_superuser else "false"},
    )


async def clear_tenant_context(session: AsyncSession) -> None:
    """Clear tenant context before returning pooled Postgres connections."""
    if is_sqlite:
        return
    try:
        await session.execute(
            text("SELECT set_config('app.tenant_id', '', true)")
        )
        await session.execute(
            text("SELECT set_config('app.is_superuser', 'false', true)")
        )
    except SQLAlchemyError:
        return


async def _sync_configured_oidc_providers(session: AsyncSession) -> None:
    """Synchronize file-managed OIDC providers into tenant-scoped records."""

    if not settings.oidc_providers:
        return

    from app.core.payroll_framework import DEFAULT_TENANT_ID
    from app.models.identity import OidcProvider
    from app.models.tenant import Tenant

    for configured in settings.oidc_providers:
        tenant_id = UUID(configured.tenant_id) if configured.tenant_id else DEFAULT_TENANT_ID
        await set_tenant_context(session, tenant_id, is_superuser=True)
        tenant = await session.get(Tenant, tenant_id)
        if tenant is None:
            raise RuntimeError(
                f"OIDC provider {configured.code!r} references unknown tenant {tenant_id}"
            )
        result = await session.execute(
            select(OidcProvider).where(
                OidcProvider.tenant_id == tenant_id,
                OidcProvider.code == configured.code,
            )
        )
        provider = result.scalar_one_or_none()
        values = configured.model_dump(exclude={"tenant_id"})
        if provider is None:
            session.add(OidcProvider(tenant_id=tenant_id, **values))
        else:
            for field, value in values.items():
                setattr(provider, field, value)
    await session.flush()
    await set_tenant_context(session, DEFAULT_TENANT_ID, is_superuser=True)


async def sync_configured_oidc_providers() -> None:
    """Apply configured OIDC providers after migrations and tenant seeding."""

    if not settings.oidc_providers:
        return
    async with AsyncSessionLocal() as session:
        await _sync_configured_oidc_providers(session)
        await session.commit()


async def init_local_database() -> None:
    """Create SQLite tables and seed a development admin when possible."""
    if settings.app_env == "production":
        await sync_configured_oidc_providers()
        return

    from app.core.payroll_framework import (
        DEFAULT_TENANT,
        DEFAULT_TENANT_ID,
        ROLE_PERMISSION_CODES,
        SYSTEM_PERMISSIONS,
        SYSTEM_ROLES,
    )
    from app.core.security import hash_password
    from app.models.rbac import Permission, Role, RolePermission, UserTenantRole
    from app.models.tenant import Tenant

    try:
        if is_sqlite:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
                await _migrate_sqlite_m2(connection)
                await _migrate_sqlite_m4(connection)
                await _migrate_sqlite_m5(connection)
                await _migrate_sqlite_m6(connection)
                await _migrate_sqlite_m7(connection)
                await _migrate_sqlite_m8(connection)
                await _migrate_sqlite_m9(connection)

        async with AsyncSessionLocal() as session:
            from datetime import date

            from app.core.ni import NI_TAX_YEAR_REFERENCES
            from app.core.paye import PAYE_TAX_YEAR_REFERENCES
            from app.core.pension import default_rate_row
            from app.core.statutory_payments import default_rate_rows
            from app.models.ni import NationalInsuranceTaxYearReference
            from app.models.paye import PayeTaxYearReference
            from app.models.pension import PensionRateReference
            from app.models.statutory_payments import StatutoryPaymentRateReference

            # M2 and M8 use FORCE ROW LEVEL SECURITY. Startup seeding is a
            # controlled system operation and must use the same explicit
            # context mechanism as authenticated tenant requests.
            await set_tenant_context(session, DEFAULT_TENANT_ID, is_superuser=True)

            tenant_record = await session.get(Tenant, DEFAULT_TENANT_ID)
            if tenant_record is None:
                result = await session.execute(
                    select(Tenant).where(Tenant.slug == DEFAULT_TENANT["slug"])
                )
                tenant_record = result.scalar_one_or_none()
            if tenant_record is None:
                tenant_record = Tenant(**DEFAULT_TENANT)
                session.add(tenant_record)
                await session.flush()
            assert tenant_record is not None

            role_by_code: dict[str, Role] = {}
            for role_data in SYSTEM_ROLES:
                role_result = await session.execute(
                    select(Role).where(Role.code == role_data["code"])
                )
                found_role: Role | None = role_result.scalar_one_or_none()
                if found_role is None:
                    found_role = Role(**role_data)
                    session.add(found_role)
                    await session.flush()
                role_by_code[found_role.code] = found_role

            permission_by_code: dict[str, Permission] = {}
            for permission_data in SYSTEM_PERMISSIONS:
                permission_result = await session.execute(
                    select(Permission).where(Permission.code == permission_data["code"])
                )
                found_permission: Permission | None = permission_result.scalar_one_or_none()
                if found_permission is None:
                    found_permission = Permission(**permission_data)
                    session.add(found_permission)
                    await session.flush()
                permission_by_code[found_permission.code] = found_permission

            for role_code, permission_codes in ROLE_PERMISSION_CODES.items():
                role = role_by_code[role_code]
                for permission_code in permission_codes:
                    permission = permission_by_code[permission_code]
                    result = await session.execute(
                        select(RolePermission).where(
                            RolePermission.role_id == role.id,
                            RolePermission.permission_id == permission.id,
                        )
                    )
                    if result.scalar_one_or_none() is None:
                        session.add(
                            RolePermission(
                                role_id=role.id,
                                permission_id=permission.id,
                            )
                        )

            for reference in PAYE_TAX_YEAR_REFERENCES:
                reference = cast(dict[str, Any], reference)
                paye_result = await session.execute(
                    select(PayeTaxYearReference).where(
                        PayeTaxYearReference.tax_year == reference["tax_year"],
                        PayeTaxYearReference.region == reference["region"],
                    )
                )
                if paye_result.scalar_one_or_none() is None:
                    session.add(
                        PayeTaxYearReference(
                            tax_year=reference["tax_year"],
                            region=reference["region"],
                            personal_allowance=reference["personal_allowance"],
                            basic_rate_limit=reference["basic_rate_limit"],
                            higher_rate_limit=reference["higher_rate_limit"],
                            basic_rate=reference["basic_rate"],
                            higher_rate=reference["higher_rate"],
                            additional_rate=reference["additional_rate"],
                            emergency_tax_code=reference["emergency_tax_code"],
                            effective_from=date.fromisoformat(str(reference["effective_from"])),
                            effective_to=date.fromisoformat(str(reference["effective_to"])),
                            source=reference["source"],
                        )
                    )

            for reference in NI_TAX_YEAR_REFERENCES:
                reference = cast(dict[str, Any], reference)
                ni_result = await session.execute(
                    select(NationalInsuranceTaxYearReference).where(
                        NationalInsuranceTaxYearReference.tax_year == reference["tax_year"],
                        NationalInsuranceTaxYearReference.region == reference["region"],
                    )
                )
                if ni_result.scalar_one_or_none() is None:
                    session.add(
                        NationalInsuranceTaxYearReference(
                            tax_year=reference["tax_year"],
                            region=reference["region"],
                            lower_earnings_limit=reference["lower_earnings_limit"],
                            primary_threshold=reference["primary_threshold"],
                            secondary_threshold=reference["secondary_threshold"],
                            freeport_upper_secondary_threshold=reference[
                                "freeport_upper_secondary_threshold"
                            ],
                            investment_zone_upper_secondary_threshold=reference[
                                "investment_zone_upper_secondary_threshold"
                            ],
                            upper_secondary_threshold=reference[
                                "upper_secondary_threshold"
                            ],
                            apprentice_upper_secondary_threshold=reference[
                                "apprentice_upper_secondary_threshold"
                            ],
                            veterans_upper_secondary_threshold=reference[
                                "veterans_upper_secondary_threshold"
                            ],
                            upper_earnings_limit=reference["upper_earnings_limit"],
                            employee_main_rate=reference["employee_main_rate"],
                            employee_reduced_rate=reference["employee_reduced_rate"],
                            employee_deferred_rate=reference["employee_deferred_rate"],
                            employee_additional_rate=reference[
                                "employee_additional_rate"
                            ],
                            employer_rate=reference["employer_rate"],
                            effective_from=date.fromisoformat(str(reference["effective_from"])),
                            effective_to=date.fromisoformat(str(reference["effective_to"])),
                            source=reference["source"],
                        )
                    )

            for reference in default_rate_rows():
                statutory_result = await session.execute(
                    select(StatutoryPaymentRateReference).where(
                        StatutoryPaymentRateReference.tax_year == reference["tax_year"],
                        StatutoryPaymentRateReference.payment_type
                        == reference["payment_type"],
                    )
                )
                if statutory_result.scalar_one_or_none() is None:
                    session.add(StatutoryPaymentRateReference(**reference))

            pension_reference = default_rate_row()
            pension_result = await session.execute(
                select(PensionRateReference).where(
                    PensionRateReference.tax_year == pension_reference["tax_year"],
                    PensionRateReference.rule_version == pension_reference["rule_version"],
                )
            )
            if pension_result.scalar_one_or_none() is None:
                session.add(PensionRateReference(**pension_reference))

            user_result = await session.execute(
                select(User).where(User.email == settings.local_admin_email)
            )
            user: User | None = user_result.scalar_one_or_none()
            if user is None:
                user = User(
                    email=settings.local_admin_email,
                    full_name="Local Administrator",
                    hashed_password=hash_password(settings.local_admin_password_value),
                    role="super_admin",
                    is_active=True,
                    is_superuser=True,
                )
                session.add(user)
                await session.flush()

            tenant_owner = role_by_code["tenant_owner"]
            tenant_role_result = await session.execute(
                select(UserTenantRole).where(
                    UserTenantRole.user_id == user.id,
                    UserTenantRole.tenant_id == tenant_record.id,
                    UserTenantRole.role_id == tenant_owner.id,
                )
            )
            if tenant_role_result.scalar_one_or_none() is None:
                session.add(
                    UserTenantRole(
                        user_id=user.id,
                        tenant_id=tenant_record.id,
                        role_id=tenant_owner.id,
                        is_active=True,
                    )
                )

            await session.commit()
        await sync_configured_oidc_providers()
    except SQLAlchemyError:
        if settings.app_env == "test":
            raise
        # Liveness can still pass when a native dev database is not running;
        # readiness remains the source of truth for DB availability.
        return


async def _migrate_sqlite_m2(connection) -> None:  # type: ignore[no-untyped-def]
    """Patch an existing local SQLite M1 database into the M2 shape."""
    from app.core.payroll_framework import DEFAULT_TENANT_ID

    result = await connection.execute(text("PRAGMA table_info(employees)"))
    columns = {row[1] for row in result.fetchall()}
    if not columns:
        return

    additions = {
        "tenant_id": "ALTER TABLE employees ADD COLUMN tenant_id CHAR(32)",
        "employee_number": "ALTER TABLE employees ADD COLUMN employee_number VARCHAR(40)",
        "ni_category": (
            "ALTER TABLE employees ADD COLUMN ni_category VARCHAR(1) NOT NULL DEFAULT 'A'"
        ),
        "employment_status": (
            "ALTER TABLE employees ADD COLUMN employment_status VARCHAR(20) "
            "NOT NULL DEFAULT 'active'"
        ),
    }
    for column, statement in additions.items():
        if column not in columns:
            await connection.execute(text(statement))

    await connection.execute(
        text(
            "UPDATE employees SET tenant_id = :tenant_id "
            "WHERE tenant_id IS NULL OR tenant_id = ''"
        ),
        {"tenant_id": DEFAULT_TENANT_ID.hex},
    )
    await connection.execute(
        text(
            "UPDATE employees "
            "SET employee_number = 'EMP-' || upper(substr(hex(randomblob(4)), 1, 8)) "
            "WHERE employee_number IS NULL OR employee_number = ''"
        )
    )


async def _migrate_sqlite_m4(connection) -> None:  # type: ignore[no-untyped-def]
    """Patch existing local SQLite payroll tables into the M4 PAYE shape."""
    result = await connection.execute(text("PRAGMA table_info(pay_runs)"))
    pay_run_columns = {row[1] for row in result.fetchall()}
    if pay_run_columns and "total_paye_tax" not in pay_run_columns:
        await connection.execute(
            text(
                "ALTER TABLE pay_runs ADD COLUMN total_paye_tax NUMERIC(14, 2) "
                "NOT NULL DEFAULT 0.00"
            )
        )

    result = await connection.execute(text("PRAGMA table_info(payroll_run_lines)"))
    line_columns = {row[1] for row in result.fetchall()}
    if not line_columns:
        return
    additions = {
        "taxable_pay": (
            "ALTER TABLE payroll_run_lines ADD COLUMN taxable_pay NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "paye_tax": (
            "ALTER TABLE payroll_run_lines ADD COLUMN paye_tax NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "tax_code": (
            "ALTER TABLE payroll_run_lines ADD COLUMN tax_code VARCHAR(10) "
            "NOT NULL DEFAULT '1257L'"
        ),
        "tax_basis": (
            "ALTER TABLE payroll_run_lines ADD COLUMN tax_basis VARCHAR(20) "
            "NOT NULL DEFAULT 'cumulative'"
        ),
        "tax_allowance": (
            "ALTER TABLE payroll_run_lines ADD COLUMN tax_allowance NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "tax_due_to_date": (
            "ALTER TABLE payroll_run_lines ADD COLUMN tax_due_to_date NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "tax_paid_to_date": (
            "ALTER TABLE payroll_run_lines ADD COLUMN tax_paid_to_date NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
    }
    for column, statement in additions.items():
        if column not in line_columns:
            await connection.execute(text(statement))


async def _migrate_sqlite_m5(connection) -> None:  # type: ignore[no-untyped-def]
    """Patch existing local SQLite payroll tables into the M5 NI shape."""
    result = await connection.execute(text("PRAGMA table_info(employees)"))
    employee_columns = {row[1] for row in result.fetchall()}
    employee_additions = {
        "is_director": (
            "ALTER TABLE employees ADD COLUMN is_director BOOLEAN NOT NULL DEFAULT 0"
        ),
        "director_ni_method": (
            "ALTER TABLE employees ADD COLUMN director_ni_method VARCHAR(20) "
            "NOT NULL DEFAULT 'annual'"
        ),
        "director_appointment_date": (
            "ALTER TABLE employees ADD COLUMN director_appointment_date DATE"
        ),
    }
    for column, statement in employee_additions.items():
        if employee_columns and column not in employee_columns:
            await connection.execute(text(statement))

    result = await connection.execute(text("PRAGMA table_info(pay_runs)"))
    pay_run_columns = {row[1] for row in result.fetchall()}
    pay_run_additions = {
        "total_employee_ni": (
            "ALTER TABLE pay_runs ADD COLUMN total_employee_ni NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "total_employer_ni": (
            "ALTER TABLE pay_runs ADD COLUMN total_employer_ni NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "employer_payroll_cost": (
            "ALTER TABLE pay_runs ADD COLUMN employer_payroll_cost NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
    }
    for column, statement in pay_run_additions.items():
        if pay_run_columns and column not in pay_run_columns:
            await connection.execute(text(statement))

    result = await connection.execute(text("PRAGMA table_info(payroll_run_lines)"))
    line_columns = {row[1] for row in result.fetchall()}
    line_additions = {
        "ni_category": (
            "ALTER TABLE payroll_run_lines ADD COLUMN ni_category VARCHAR(1) "
            "NOT NULL DEFAULT 'A'"
        ),
        "niable_pay": (
            "ALTER TABLE payroll_run_lines ADD COLUMN niable_pay NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "employee_ni": (
            "ALTER TABLE payroll_run_lines ADD COLUMN employee_ni NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "employer_ni": (
            "ALTER TABLE payroll_run_lines ADD COLUMN employer_ni NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "ni_calculation_basis": (
            "ALTER TABLE payroll_run_lines ADD COLUMN ni_calculation_basis VARCHAR(32) "
            "NOT NULL DEFAULT 'period'"
        ),
        "ni_primary_threshold": (
            "ALTER TABLE payroll_run_lines ADD COLUMN ni_primary_threshold NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "ni_secondary_threshold": (
            "ALTER TABLE payroll_run_lines ADD COLUMN ni_secondary_threshold NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "ni_upper_earnings_limit": (
            "ALTER TABLE payroll_run_lines ADD COLUMN ni_upper_earnings_limit NUMERIC(14, 2) "
            "NOT NULL DEFAULT 0.00"
        ),
        "employee_ni_due_to_date": (
            "ALTER TABLE payroll_run_lines ADD COLUMN employee_ni_due_to_date "
            "NUMERIC(14, 2) NOT NULL DEFAULT 0.00"
        ),
        "employee_ni_paid_to_date": (
            "ALTER TABLE payroll_run_lines ADD COLUMN employee_ni_paid_to_date "
            "NUMERIC(14, 2) NOT NULL DEFAULT 0.00"
        ),
        "employer_ni_due_to_date": (
            "ALTER TABLE payroll_run_lines ADD COLUMN employer_ni_due_to_date "
            "NUMERIC(14, 2) NOT NULL DEFAULT 0.00"
        ),
        "employer_ni_paid_to_date": (
            "ALTER TABLE payroll_run_lines ADD COLUMN employer_ni_paid_to_date "
            "NUMERIC(14, 2) NOT NULL DEFAULT 0.00"
        ),
    }
    for column, statement in line_additions.items():
        if line_columns and column not in line_columns:
            await connection.execute(text(statement))

    result = await connection.execute(text("PRAGMA table_info(payroll_line_items)"))
    item_columns = {row[1] for row in result.fetchall()}
    if item_columns and "niable" not in item_columns:
        await connection.execute(
            text(
                "ALTER TABLE payroll_line_items ADD COLUMN niable BOOLEAN "
                "NOT NULL DEFAULT 1"
            )
        )


async def _migrate_sqlite_m6(connection) -> None:  # type: ignore[no-untyped-def]
    """Patch local SQLite databases into the M6 RTI/FPS shape."""
    await connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS hmrc_connections (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                environment VARCHAR(20) NOT NULL DEFAULT 'sandbox',
                auth_mode VARCHAR(32) NOT NULL DEFAULT 'transaction_engine',
                status VARCHAR(32) NOT NULL DEFAULT 'not_configured',
                sender_id_mask VARCHAR(64),
                credential_secret_ref VARCHAR(255),
                vendor_id VARCHAR(80),
                product_id VARCHAR(80),
                last_tested_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                PRIMARY KEY (id),
                CONSTRAINT uq_hmrc_connections_tenant_environment
                    UNIQUE (tenant_id, environment),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
            )
            """
        )
    )


async def _migrate_sqlite_m9(connection) -> None:  # type: ignore[no-untyped-def]
    """Patch existing native SQLite databases into the M9 column shape."""
    migrations = {
        "employees": {
            "date_of_birth": "ALTER TABLE employees ADD COLUMN date_of_birth DATE",
            "ordinarily_works_in_uk": "ALTER TABLE employees ADD COLUMN ordinarily_works_in_uk BOOLEAN NOT NULL DEFAULT 1",
        },
        "users": {
            "mfa_enabled": "ALTER TABLE users ADD COLUMN mfa_enabled BOOLEAN NOT NULL DEFAULT 0",
        },
        "pay_runs": {
            "total_employee_pension": "ALTER TABLE pay_runs ADD COLUMN total_employee_pension NUMERIC(14, 2) NOT NULL DEFAULT 0.00",
            "total_employer_pension": "ALTER TABLE pay_runs ADD COLUMN total_employer_pension NUMERIC(14, 2) NOT NULL DEFAULT 0.00",
        },
        "payroll_run_lines": {
            "qualifying_earnings": "ALTER TABLE payroll_run_lines ADD COLUMN qualifying_earnings NUMERIC(14, 2) NOT NULL DEFAULT 0.00",
            "employee_pension": "ALTER TABLE payroll_run_lines ADD COLUMN employee_pension NUMERIC(14, 2) NOT NULL DEFAULT 0.00",
            "employer_pension": "ALTER TABLE payroll_run_lines ADD COLUMN employer_pension NUMERIC(14, 2) NOT NULL DEFAULT 0.00",
            "pension_scheme_id": "ALTER TABLE payroll_run_lines ADD COLUMN pension_scheme_id CHAR(32)",
        },
    }
    for table, additions in migrations.items():
        result = await connection.execute(text(f"PRAGMA table_info({table})"))
        columns = {row[1] for row in result.fetchall()}
        for column, statement in additions.items():
            if columns and column not in columns:
                await connection.execute(text(statement))


async def _migrate_sqlite_m7(connection) -> None:  # type: ignore[no-untyped-def]
    """Patch local SQLite databases into the M7 RTI/EPS shape."""
    result = await connection.execute(text("PRAGMA table_info(rti_submissions)"))
    submission_columns_info = result.fetchall()
    submission_columns = {row[1]: row for row in submission_columns_info}
    if not submission_columns:
        return

    if submission_columns.get("pay_run_id") and submission_columns["pay_run_id"][3]:
        await _rebuild_sqlite_rti_submissions_m7(connection)
        result = await connection.execute(text("PRAGMA table_info(rti_submissions)"))
        submission_columns = {row[1]: row for row in result.fetchall()}

    additions = {
        "tax_month": "ALTER TABLE rti_submissions ADD COLUMN tax_month INTEGER",
        "period_start": "ALTER TABLE rti_submissions ADD COLUMN period_start DATE",
        "period_end": "ALTER TABLE rti_submissions ADD COLUMN period_end DATE",
        "correction_of_submission_id": (
            "ALTER TABLE rti_submissions ADD COLUMN correction_of_submission_id CHAR(32)"
        ),
        "retry_after_at": "ALTER TABLE rti_submissions ADD COLUMN retry_after_at DATETIME",
        "reconciled_at": "ALTER TABLE rti_submissions ADD COLUMN reconciled_at DATETIME",
    }
    for column, statement in additions.items():
        if column not in submission_columns:
            await connection.execute(text(statement))

    await connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS rti_eps_details (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                submission_id CHAR(32) NOT NULL,
                tax_year INTEGER NOT NULL,
                tax_month INTEGER NOT NULL,
                period_start DATE NOT NULL,
                period_end DATE NOT NULL,
                no_payment_for_period BOOLEAN NOT NULL DEFAULT 0,
                period_of_inactivity_from DATE,
                period_of_inactivity_to DATE,
                employment_allowance_claim BOOLEAN NOT NULL DEFAULT 0,
                apprenticeship_levy_due_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                cis_deductions_suffered_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                smp_recovered_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                smp_compensation_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                spp_recovered_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                spp_compensation_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                sap_recovered_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                sap_compensation_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                shpp_recovered_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                shpp_compensation_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                spbp_recovered_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                spbp_compensation_ytd NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                PRIMARY KEY (id),
                CONSTRAINT uq_rti_eps_details_submission_id UNIQUE (submission_id),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
                FOREIGN KEY(submission_id) REFERENCES rti_submissions (id) ON DELETE CASCADE
            )
            """
        )
    )
    await connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS rti_retry_jobs (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                submission_id CHAR(32) NOT NULL,
                status VARCHAR(32) NOT NULL DEFAULT 'queued',
                reason VARCHAR(500) NOT NULL,
                attempts_count INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                next_attempt_at DATETIME NOT NULL,
                locked_at DATETIME,
                last_error VARCHAR(500),
                created_by_user_id CHAR(32),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                PRIMARY KEY (id),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
                FOREIGN KEY(submission_id) REFERENCES rti_submissions (id) ON DELETE CASCADE,
                FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
            )
            """
        )
    )
    await connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS rti_reconciliation_items (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                submission_id CHAR(32) NOT NULL,
                tax_year INTEGER NOT NULL,
                tax_month INTEGER,
                period_number INTEGER NOT NULL,
                item_type VARCHAR(40) NOT NULL DEFAULT 'submission',
                status VARCHAR(32) NOT NULL DEFAULT 'open',
                expected_amount NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                hmrc_amount NUMERIC(14, 2),
                difference_amount NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
                hmrc_reference VARCHAR(120),
                description VARCHAR(500) NOT NULL,
                resolved_at DATETIME,
                resolved_by_user_id CHAR(32),
                resolution_note VARCHAR(500),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                PRIMARY KEY (id),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
                FOREIGN KEY(submission_id) REFERENCES rti_submissions (id) ON DELETE CASCADE,
                FOREIGN KEY(resolved_by_user_id) REFERENCES users (id) ON DELETE SET NULL
            )
            """
        )
    )


async def _migrate_sqlite_m8(connection) -> None:  # type: ignore[no-untyped-def]
    """Apply additive M8 changes to an existing local SQLite database."""
    tenant_columns = await connection.execute(text("PRAGMA table_info(tenants)"))
    if not any(row[1] == "small_employer_relief_claimed" for row in tenant_columns.fetchall()):
        await connection.execute(
            text(
                "ALTER TABLE tenants ADD COLUMN small_employer_relief_claimed "
                "BOOLEAN NOT NULL DEFAULT 0"
            )
        )

    claim_columns = await connection.execute(
        text("PRAGMA table_info(statutory_payment_claims)")
    )
    if not any(row[1] == "tax_year" for row in claim_columns.fetchall()):
        await connection.execute(
            text(
                "ALTER TABLE statutory_payment_claims ADD COLUMN tax_year "
                "INTEGER NOT NULL DEFAULT 2026"
            )
        )

    claim_columns = await connection.execute(
        text("PRAGMA table_info(statutory_payment_claims)")
    )
    if not any(row[1] == "replaces_contract_pay" for row in claim_columns.fetchall()):
        await connection.execute(
            text(
                "ALTER TABLE statutory_payment_claims ADD COLUMN "
                "replaces_contract_pay BOOLEAN NOT NULL DEFAULT 1"
            )
        )

    await connection.execute(
        text(
            "UPDATE statutory_payment_rate_references "
            "SET effective_from = '2026-04-05' "
            "WHERE tax_year = 2026 AND payment_type = 'SMP' "
            "AND effective_from = '2026-04-06'"
        )
    )
    await connection.execute(
        text(
            "UPDATE statutory_payment_rate_references "
            "SET earnings_threshold = 129.00 "
            "WHERE tax_year = 2026 AND payment_type = 'SPP' "
            "AND earnings_threshold = 0.00"
        )
    )
    await connection.execute(
        text(
            "UPDATE statutory_payment_rate_references "
            "SET compensation_percentage = 0.09 "
            "WHERE tax_year = 2026 AND payment_type IN ('SMP', 'SPP') "
            "AND compensation_percentage = 0.17"
        )
    )


async def _rebuild_sqlite_rti_submissions_m7(connection) -> None:  # type: ignore[no-untyped-def]
    """Rebuild the M6 SQLite RTI table so EPS submissions can omit pay_run_id."""
    await connection.execute(text("PRAGMA foreign_keys=OFF"))
    await connection.execute(
        text("ALTER TABLE rti_submissions RENAME TO rti_submissions_m6_backup")
    )
    await connection.execute(
        text(
            """
            CREATE TABLE rti_submissions (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                pay_run_id CHAR(32),
                submission_type VARCHAR(10) NOT NULL DEFAULT 'FPS',
                environment VARCHAR(20) NOT NULL DEFAULT 'sandbox',
                status VARCHAR(32) NOT NULL DEFAULT 'draft',
                tax_year INTEGER NOT NULL,
                period_number INTEGER NOT NULL,
                tax_month INTEGER,
                period_start DATE,
                period_end DATE,
                correction_of_submission_id CHAR(32),
                correlation_id VARCHAR(80) NOT NULL,
                conversation_id VARCHAR(120),
                message_class VARCHAR(80) NOT NULL DEFAULT 'HMRC-PAYE-RTI-FPS',
                gateway_test BOOLEAN NOT NULL DEFAULT 1,
                final_submission_for_year BOOLEAN NOT NULL DEFAULT 0,
                late_reporting_reason VARCHAR(1),
                payload_hash VARCHAR(64) NOT NULL,
                xml_hash VARCHAR(64) NOT NULL,
                irmark VARCHAR(64) NOT NULL,
                redacted_xml_preview TEXT NOT NULL,
                xml_payload TEXT NOT NULL,
                validation_errors JSON NOT NULL DEFAULT '[]',
                hmrc_response_code VARCHAR(80),
                hmrc_response_message VARCHAR(500),
                hmrc_correlation_id VARCHAR(120),
                submitted_at DATETIME,
                accepted_at DATETIME,
                rejected_at DATETIME,
                retry_after_at DATETIME,
                reconciled_at DATETIME,
                created_by_user_id CHAR(32),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                PRIMARY KEY (id),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
                FOREIGN KEY(pay_run_id) REFERENCES pay_runs (id) ON DELETE CASCADE,
                FOREIGN KEY(correction_of_submission_id)
                    REFERENCES rti_submissions (id) ON DELETE SET NULL,
                FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
            )
            """
        )
    )
    await connection.execute(
        text(
            """
            INSERT INTO rti_submissions (
                id, tenant_id, pay_run_id, submission_type, environment, status,
                tax_year, period_number, correlation_id, conversation_id,
                message_class, gateway_test, final_submission_for_year,
                late_reporting_reason, payload_hash, xml_hash, irmark,
                redacted_xml_preview, xml_payload, validation_errors,
                hmrc_response_code, hmrc_response_message, hmrc_correlation_id,
                submitted_at, accepted_at, rejected_at, created_by_user_id,
                created_at, updated_at
            )
            SELECT
                id, tenant_id, pay_run_id, submission_type, environment, status,
                tax_year, period_number, correlation_id, conversation_id,
                message_class, gateway_test, final_submission_for_year,
                late_reporting_reason, payload_hash, xml_hash, irmark,
                redacted_xml_preview, xml_payload, validation_errors,
                hmrc_response_code, hmrc_response_message, hmrc_correlation_id,
                submitted_at, accepted_at, rejected_at, created_by_user_id,
                created_at, updated_at
            FROM rti_submissions_m6_backup
            """
        )
    )
    await connection.execute(text("DROP TABLE rti_submissions_m6_backup"))
    await connection.execute(text("PRAGMA foreign_keys=ON"))
    await connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS employee_rti_profiles (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                employee_id CHAR(32) NOT NULL,
                title VARCHAR(35),
                date_of_birth DATE,
                gender VARCHAR(1),
                address_line_1 VARCHAR(100),
                address_line_2 VARCHAR(100),
                city VARCHAR(80),
                county VARCHAR(80),
                postcode VARCHAR(12),
                country VARCHAR(2) NOT NULL DEFAULT 'GB',
                payroll_id VARCHAR(35) NOT NULL,
                old_payroll_id VARCHAR(35),
                payroll_id_changed BOOLEAN NOT NULL DEFAULT 0,
                irregular_payment_pattern BOOLEAN NOT NULL DEFAULT 0,
                hours_normally_worked VARCHAR(1),
                starter_declaration VARCHAR(1),
                workplace_postcode VARCHAR(12),
                leaving_date DATE,
                payment_after_leaving BOOLEAN NOT NULL DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                PRIMARY KEY (id),
                CONSTRAINT uq_employee_rti_profiles_employee_id UNIQUE (employee_id),
                CONSTRAINT uq_employee_rti_profiles_tenant_payroll_id
                    UNIQUE (tenant_id, payroll_id),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
                FOREIGN KEY(employee_id) REFERENCES employees (id) ON DELETE CASCADE
            )
            """
        )
    )
    await connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS rti_submissions (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                pay_run_id CHAR(32) NOT NULL,
                submission_type VARCHAR(10) NOT NULL DEFAULT 'FPS',
                environment VARCHAR(20) NOT NULL DEFAULT 'sandbox',
                status VARCHAR(32) NOT NULL DEFAULT 'draft',
                tax_year INTEGER NOT NULL,
                period_number INTEGER NOT NULL,
                correlation_id VARCHAR(80) NOT NULL,
                conversation_id VARCHAR(120),
                message_class VARCHAR(80) NOT NULL DEFAULT 'HMRC-PAYE-RTI-FPS',
                gateway_test BOOLEAN NOT NULL DEFAULT 1,
                final_submission_for_year BOOLEAN NOT NULL DEFAULT 0,
                late_reporting_reason VARCHAR(1),
                payload_hash VARCHAR(64) NOT NULL,
                xml_hash VARCHAR(64) NOT NULL,
                irmark VARCHAR(64) NOT NULL,
                redacted_xml_preview TEXT NOT NULL,
                xml_payload TEXT NOT NULL,
                validation_errors JSON NOT NULL DEFAULT '[]',
                hmrc_response_code VARCHAR(80),
                hmrc_response_message VARCHAR(500),
                hmrc_correlation_id VARCHAR(120),
                submitted_at DATETIME,
                accepted_at DATETIME,
                rejected_at DATETIME,
                created_by_user_id CHAR(32),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                PRIMARY KEY (id),
                CONSTRAINT uq_rti_submissions_tenant_run_type_environment
                    UNIQUE (tenant_id, pay_run_id, submission_type, environment),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
                FOREIGN KEY(pay_run_id) REFERENCES pay_runs (id) ON DELETE CASCADE,
                FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
            )
            """
        )
    )
    await connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS rti_submission_attempts (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                submission_id CHAR(32) NOT NULL,
                attempt_number INTEGER NOT NULL,
                endpoint_url VARCHAR(500) NOT NULL,
                request_xml_hash VARCHAR(64) NOT NULL,
                http_status INTEGER,
                response_code VARCHAR(80),
                response_message VARCHAR(500),
                redacted_response_body TEXT,
                error_type VARCHAR(80),
                started_at DATETIME NOT NULL,
                completed_at DATETIME,
                PRIMARY KEY (id),
                CONSTRAINT uq_rti_submission_attempts_submission_number
                    UNIQUE (submission_id, attempt_number),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
                FOREIGN KEY(submission_id) REFERENCES rti_submissions (id) ON DELETE CASCADE
            )
            """
        )
    )
    await connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS rti_submission_events (
                id CHAR(32) NOT NULL,
                tenant_id CHAR(32) NOT NULL,
                submission_id CHAR(32) NOT NULL,
                event_type VARCHAR(80) NOT NULL,
                from_status VARCHAR(32),
                to_status VARCHAR(32),
                payload JSON NOT NULL DEFAULT '{}',
                created_by_user_id CHAR(32),
                created_at DATETIME NOT NULL,
                PRIMARY KEY (id),
                FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
                FOREIGN KEY(submission_id) REFERENCES rti_submissions (id) ON DELETE CASCADE,
                FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
            )
            """
        )
    )
