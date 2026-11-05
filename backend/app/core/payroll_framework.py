"""Milestone 2 payroll framework reference data."""
from __future__ import annotations

from uuid import UUID

from app.core.ni import NI_CATEGORIES as NI_CATEGORIES
from app.core.ni import NI_CATEGORY_CODES as NI_CATEGORY_CODES
from app.core.paye import TAX_CODE_TREATMENTS as TAX_CODE_TREATMENTS

DEFAULT_TENANT_ID = UUID("00000000-0000-4000-8000-000000000001")
DEFAULT_TENANT = {
    "id": DEFAULT_TENANT_ID,
    "name": "Snovasys Futuristic Technologies",
    "legal_name": "Snovasys Software Solutions Ltd",
    "slug": "snovasys-futuristic",
    "company_registration_number": None,
    "paye_reference": "120/AB45678",
    "accounts_office_reference": "123PA00045678",
    "default_pay_frequency": "monthly",
    "status": "active",
}

PAY_FREQUENCIES = [
    {
        "code": "weekly",
        "label": "Weekly",
        "periods_per_tax_year": 52,
        "hmrc_payment_frequency": "W1",
    },
    {
        "code": "fortnightly",
        "label": "Fortnightly",
        "periods_per_tax_year": 26,
        "hmrc_payment_frequency": "W2",
    },
    {
        "code": "four_weekly",
        "label": "Four weekly",
        "periods_per_tax_year": 13,
        "hmrc_payment_frequency": "W4",
    },
    {
        "code": "monthly",
        "label": "Monthly",
        "periods_per_tax_year": 12,
        "hmrc_payment_frequency": "M1",
    },
]

CONTRACT_TYPES = [
    {"code": "permanent", "label": "Permanent"},
    {"code": "fixed_term", "label": "Fixed term"},
    {"code": "apprentice", "label": "Apprentice"},
    {"code": "casual", "label": "Casual"},
]

SYSTEM_ROLES = [
    {
        "code": "tenant_owner",
        "name": "Tenant owner",
        "description": "Full access to employer setup and payroll operations.",
    },
    {
        "code": "payroll_admin",
        "name": "Payroll admin",
        "description": "Manage employees, contracts and payroll runs.",
    },
    {
        "code": "payroll_viewer",
        "name": "Payroll viewer",
        "description": "Read-only payroll and employee access.",
    },
    {
        "code": "employee_self_service",
        "name": "Employee self service",
        "description": "Restricted employee self-service access.",
    },
]

SYSTEM_PERMISSIONS = [
    {
        "code": "tenants:manage",
        "description": "Create and maintain employer tenants.",
    },
    {
        "code": "rbac:manage",
        "description": "Assign users to tenant roles.",
    },
    {
        "code": "employees:read",
        "description": "Read employee records.",
    },
    {
        "code": "employees:write",
        "description": "Create and update employee records.",
    },
    {
        "code": "contracts:manage",
        "description": "Maintain employment contracts and pay frequencies.",
    },
    {
        "code": "payroll:read",
        "description": "Read payroll periods, runs and ledger evidence.",
    },
    {
        "code": "payroll:run",
        "description": "Execute payroll calculations and pay runs.",
    },
    {
        "code": "rti:read",
        "description": (
            "Read HMRC RTI readiness, FPS/EPS drafts, retries and reconciliation evidence."
        ),
    },
    {
        "code": "rti:submit",
        "description": (
            "Create, validate, submit, retry and correct HMRC RTI FPS/EPS returns."
        ),
    },
    {
        "code": "hmrc:manage",
        "description": "Configure tenant HMRC gateway connection metadata.",
    },
    {
        "code": "statutory:read",
        "description": "Read statutory payment claims, rates, schedules and allocations.",
    },
    {
        "code": "statutory:write",
        "description": "Create and update SSP, SMP and SPP claims and absence evidence.",
    },
    {
        "code": "statutory:approve",
        "description": "Assess, approve and reject statutory payment claims.",
    },
    {
        "code": "pension:read",
        "description": "Read pension schemes, assessments, memberships and contributions.",
    },
    {
        "code": "pension:manage",
        "description": "Configure pension schemes and worker membership lifecycle.",
    },
    {
        "code": "pension:submit",
        "description": "Create and submit pension provider batches.",
    },
    {
        "code": "auth:sso:manage",
        "description": "Configure tenant OpenID Connect providers.",
    },
    {
        "code": "auth:mfa:manage",
        "description": "Manage privileged multi-factor authentication settings.",
    },
]

ROLE_PERMISSION_CODES = {
    "tenant_owner": [
        "tenants:manage",
        "rbac:manage",
        "employees:read",
        "employees:write",
        "contracts:manage",
        "payroll:read",
        "payroll:run",
        "rti:read",
        "rti:submit",
        "hmrc:manage",
        "statutory:read",
        "statutory:write",
        "statutory:approve",
        "pension:read",
        "pension:manage",
        "pension:submit",
        "auth:sso:manage",
        "auth:mfa:manage",
    ],
    "payroll_admin": [
        "employees:read",
        "employees:write",
        "contracts:manage",
        "payroll:read",
        "payroll:run",
        "rti:read",
        "rti:submit",
        "hmrc:manage",
        "statutory:read",
        "statutory:write",
        "statutory:approve",
        "pension:read",
        "pension:manage",
        "pension:submit",
        "auth:mfa:manage",
    ],
    "payroll_viewer": ["employees:read", "payroll:read", "rti:read", "statutory:read", "pension:read"],
    "employee_self_service": ["employees:read"],
}

PAY_FREQUENCY_CODES = {item["code"] for item in PAY_FREQUENCIES}
CONTRACT_TYPE_CODES = {item["code"] for item in CONTRACT_TYPES}

HMRC_ENVIRONMENTS = [
    {"code": "sandbox", "label": "HMRC test service"},
    {"code": "production", "label": "HMRC live service"},
]

RTI_HOURS_BANDS = [
    {"code": "A", "label": "Up to 15.99 hours"},
    {"code": "B", "label": "16 to 23.99 hours"},
    {"code": "C", "label": "24 to 29.99 hours"},
    {"code": "D", "label": "30 hours or more"},
    {"code": "E", "label": "Other"},
]

RTI_STARTER_DECLARATIONS = [
    {"code": "A", "label": "First job since last 6 April"},
    {"code": "B", "label": "Only job, but had another job or benefits this tax year"},
    {"code": "C", "label": "Has another job or pension"},
]

RTI_LATE_REPORTING_REASONS = [
    {"code": "A", "label": "Notional payment"},
    {"code": "B", "label": "Payment after leaving"},
    {"code": "C", "label": "No employer PAYE reference"},
    {"code": "D", "label": "Reasonable excuse"},
    {"code": "E", "label": "Correction to earlier submission"},
    {"code": "F", "label": "Micro employer easement"},
    {"code": "G", "label": "Impractical to report on or before payment"},
    {"code": "H", "label": "Other late-reporting reason"},
]
