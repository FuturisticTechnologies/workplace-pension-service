"""Provider-neutral workplace-pension submission adapters."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.pension import PensionContribution, PensionScheme


@dataclass(frozen=True)
class ProviderSubmissionResult:
    status: str
    provider_reference: str
    evidence: dict[str, Any]


class PensionProviderAdapter:
    provider_code: str

    async def submit(self, payload: dict[str, Any]) -> ProviderSubmissionResult:
        raise NotImplementedError


class DryRunPensionProviderAdapter(PensionProviderAdapter):
    def __init__(self, provider_code: str) -> None:
        self.provider_code = provider_code

    async def submit(self, payload: dict[str, Any]) -> ProviderSubmissionResult:
        payload_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
        return ProviderSubmissionResult(
            status="accepted",
            provider_reference=f"DRY-{self.provider_code.upper()}-{payload_hash[:16]}",
            evidence={"mode": "dry_run", "payload_hash": payload_hash, "provider_code": self.provider_code},
        )


def adapter_for(scheme: PensionScheme, *, dry_run: bool) -> PensionProviderAdapter:
    provider = get_settings().pension_providers.get(scheme.provider_code)
    if provider is None or not provider.enabled:
        raise ValueError(f"Pension provider {scheme.provider_code!r} is not configured")
    if not dry_run or not scheme.sandbox:
        raise ValueError("Live pension-provider submissions are disabled until provider credentials and adapters are approved")
    if not provider.sandbox:
        raise ValueError(f"Pension provider {scheme.provider_code!r} is not enabled for sandbox submissions")
    return DryRunPensionProviderAdapter(scheme.provider_code)


async def contribution_payload(db: AsyncSession, tenant_id: UUID, scheme_id: UUID, pay_run_id: UUID) -> dict[str, Any]:
    result = await db.execute(
        select(PensionContribution).where(
            PensionContribution.tenant_id == tenant_id,
            PensionContribution.scheme_id == scheme_id,
            PensionContribution.pay_run_id == pay_run_id,
        ).order_by(PensionContribution.employee_id)
    )
    contributions = result.scalars().all()
    return {
        "scheme_id": str(scheme_id),
        "pay_run_id": str(pay_run_id),
        "contributions": [
            {
                "employee_id": str(item.employee_id),
                "provider_member_reference": item.evidence.get("provider_member_reference"),
                "qualifying_earnings": str(item.qualifying_earnings),
                "employee_amount": str(item.employee_amount),
                "employer_amount": str(item.employer_amount),
                "total_amount": str(item.total_amount),
                "calculation_hash": item.calculation_hash,
            }
            for item in contributions
        ],
    }
