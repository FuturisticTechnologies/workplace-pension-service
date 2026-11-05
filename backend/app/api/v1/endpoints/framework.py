"""Payroll framework catalog endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.payroll_framework import (
    CONTRACT_TYPES,
    HMRC_ENVIRONMENTS,
    NI_CATEGORIES,
    PAY_FREQUENCIES,
    RTI_HOURS_BANDS,
    RTI_LATE_REPORTING_REASONS,
    RTI_STARTER_DECLARATIONS,
    SYSTEM_PERMISSIONS,
    SYSTEM_ROLES,
    TAX_CODE_TREATMENTS,
)
from app.core.rbac import AccessContext, require_permission
from app.schemas.framework import PayrollFrameworkRead

router = APIRouter()


@router.get("", response_model=PayrollFrameworkRead)
async def framework_catalog(
    access: AccessContext = Depends(require_permission("employees:read")),
) -> PayrollFrameworkRead:
    _ = access
    return PayrollFrameworkRead(
        pay_frequencies=PAY_FREQUENCIES,
        contract_types=CONTRACT_TYPES,
        ni_categories=NI_CATEGORIES,
        tax_code_treatments=TAX_CODE_TREATMENTS,
        hmrc_environments=HMRC_ENVIRONMENTS,
        rti_hours_bands=RTI_HOURS_BANDS,
        rti_starter_declarations=RTI_STARTER_DECLARATIONS,
        rti_late_reporting_reasons=RTI_LATE_REPORTING_REASONS,
        roles=SYSTEM_ROLES,
        permissions=SYSTEM_PERMISSIONS,
    )
