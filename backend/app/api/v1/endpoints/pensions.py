"""Milestone 9 workplace pension operations."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.pension_notices import build_notice, issue_notice
from app.core.pension_adapters import adapter_for, contribution_payload
from app.core.rbac import AccessContext, require_permission
from app.core.tenancy import resolve_tenant_id
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.payroll import PayrollRun
from app.models.pension import (
    PensionAssessment,
    PensionContribution,
    PensionMembership,
    PensionNotice,
    PensionPostponement,
    PensionRefund,
    PensionScheme,
    PensionSubmissionBatch,
    PensionSubmissionEvent,
)
from app.schemas.pension import (
    PensionAssessmentRead,
    PensionContributionRead,
    PensionMembershipRead,
    PensionNoticeOverdueRead,
    PensionNoticeRead,
    PensionPostponementCreate,
    PensionPostponementRead,
    PensionSchemeCreate,
    PensionSchemeRead,
    PensionSubmissionCreate,
    PensionSubmissionRead,
)

router = APIRouter()


def _add_years(value: date, years: int) -> date:
    try:
        return value.replace(year=value.year + years)
    except ValueError:
        return value.replace(year=value.year + years, day=28)


async def _tenant(access: AccessContext) -> UUID:
    await set_tenant_context(access.db, access.tenant_id, is_superuser=access.user.is_superuser)
    return await resolve_tenant_id(access.db, access.tenant_id)


@router.get("/schemes", response_model=list[PensionSchemeRead])
async def list_schemes(access: AccessContext = Depends(require_permission("pension:read"))) -> list[PensionSchemeRead]:
    tenant_id = await _tenant(access)
    result = await access.db.execute(select(PensionScheme).where(PensionScheme.tenant_id == tenant_id).order_by(PensionScheme.created_at))
    return [PensionSchemeRead.model_validate(item) for item in result.scalars().all()]


@router.post("/schemes", response_model=PensionSchemeRead, status_code=status.HTTP_201_CREATED)
async def create_scheme(payload: PensionSchemeCreate, access: AccessContext = Depends(require_permission("pension:manage"))) -> PensionSchemeRead:
    tenant_id = await _tenant(access)
    provider_config = get_settings().pension_providers.get(payload.provider_code)
    if provider_config is None or not provider_config.enabled:
        raise HTTPException(status_code=400, detail="Pension provider is not enabled in application configuration")
    if payload.sandbox and not provider_config.sandbox:
        raise HTTPException(status_code=400, detail="Pension provider sandbox is not enabled in application configuration")
    scheme_values = payload.model_dump()
    if scheme_values["credential_secret_ref"] is None:
        scheme_values["credential_secret_ref"] = provider_config.credential_secret_ref
    scheme = PensionScheme(**scheme_values, tenant_id=tenant_id, created_by_user_id=access.user.id)
    access.db.add(scheme)
    try:
        await access.db.flush()
        access.db.add(AuditLog(actor_user_id=access.user.id, event_type="pension.scheme_created", entity_type="pension_scheme", entity_id=str(scheme.id), payload={"provider_code": scheme.provider_code, "sandbox": scheme.sandbox}))
        await access.db.commit()
        await access.db.refresh(scheme)
    except IntegrityError as exc:
        await access.db.rollback()
        raise HTTPException(status_code=409, detail="Pension scheme reference already exists for this tenant") from exc
    return PensionSchemeRead.model_validate(scheme)


@router.get("/assessments", response_model=list[PensionAssessmentRead])
async def list_assessments(employee_id: UUID | None = None, access: AccessContext = Depends(require_permission("pension:read"))) -> list[PensionAssessmentRead]:
    tenant_id = await _tenant(access)
    stmt = select(PensionAssessment).where(PensionAssessment.tenant_id == tenant_id).order_by(PensionAssessment.assessment_date.desc())
    if employee_id is not None:
        stmt = stmt.where(PensionAssessment.employee_id == employee_id)
    result = await access.db.execute(stmt.limit(500))
    return [PensionAssessmentRead.model_validate(item) for item in result.scalars().all()]


@router.get("/memberships", response_model=list[PensionMembershipRead])
async def list_memberships(employee_id: UUID | None = None, access: AccessContext = Depends(require_permission("pension:read"))) -> list[PensionMembershipRead]:
    tenant_id = await _tenant(access)
    stmt = select(PensionMembership).where(PensionMembership.tenant_id == tenant_id).order_by(PensionMembership.created_at.desc())
    if employee_id is not None:
        stmt = stmt.where(PensionMembership.employee_id == employee_id)
    result = await access.db.execute(stmt.limit(500))
    return [PensionMembershipRead.model_validate(item) for item in result.scalars().all()]


@router.post("/memberships/{employee_id}/opt-out", response_model=PensionMembershipRead)
async def opt_out(employee_id: UUID, access: AccessContext = Depends(require_permission("pension:manage"))) -> PensionMembershipRead:
    tenant_id = await _tenant(access)
    result = await access.db.execute(select(PensionMembership).where(PensionMembership.tenant_id == tenant_id, PensionMembership.employee_id == employee_id, PensionMembership.status == "active"))
    membership = result.scalar_one_or_none()
    if membership is None:
        raise HTTPException(status_code=404, detail="Active pension membership not found")
    if membership.opt_out_deadline and date.today() > membership.opt_out_deadline:
        raise HTTPException(status_code=409, detail="The statutory opt-out window has closed")
    membership.status = "opted_out"
    membership.opt_out_date = date.today()
    contributions = (
        await access.db.execute(
            select(PensionContribution).where(
                PensionContribution.tenant_id == tenant_id,
                PensionContribution.employee_id == employee_id,
                PensionContribution.scheme_id == membership.scheme_id,
                PensionContribution.status == "calculated",
            )
        )
    ).scalars().all()
    employee_total = sum((c.employee_amount for c in contributions), Decimal("0.00"))
    employer_total = sum((c.employer_amount for c in contributions), Decimal("0.00"))
    if contributions:
        for contribution in contributions:
            contribution.status = "refund_pending"
        access.db.add(
            PensionRefund(
                tenant_id=tenant_id,
                employee_id=employee_id,
                membership_id=membership.id,
                scheme_id=membership.scheme_id,
                employee_amount=employee_total,
                employer_amount=employer_total,
                evidence={
                    "membership_id": str(membership.id),
                    "opt_out_date": membership.opt_out_date.isoformat(),
                    "contribution_ids": [str(c.id) for c in contributions],
                },
            )
        )
    access.db.add(AuditLog(actor_user_id=access.user.id, event_type="pension.membership_opted_out", entity_type="pension_membership", entity_id=str(membership.id), payload={"employee_id": str(employee_id)}))
    await access.db.commit()
    await access.db.refresh(membership)
    return PensionMembershipRead.model_validate(membership)


@router.post("/memberships/{employee_id}/opt-in", response_model=PensionMembershipRead)
async def opt_in(employee_id: UUID, access: AccessContext = Depends(require_permission("pension:manage"))) -> PensionMembershipRead:
    tenant_id = await _tenant(access)
    result = await access.db.execute(select(PensionMembership).where(PensionMembership.tenant_id == tenant_id, PensionMembership.employee_id == employee_id).order_by(PensionMembership.created_at.desc()))
    membership = result.scalars().first()
    if membership is None:
        raise HTTPException(status_code=404, detail="Pension membership does not exist; create it through a pay-run assessment")
    membership.status = "active"
    membership.opt_out_date = None
    pending = await access.db.execute(select(PensionRefund).where(PensionRefund.membership_id == membership.id, PensionRefund.status == "pending"))
    for refund in pending.scalars().all():
        refund.status = "cancelled"
        for contribution in (await access.db.execute(select(PensionContribution).where(PensionContribution.id.in_([UUID(i) for i in refund.evidence.get("contribution_ids", [])])))).scalars().all():
            contribution.status = "calculated"
    access.db.add(AuditLog(actor_user_id=access.user.id, event_type="pension.membership_opted_in", entity_type="pension_membership", entity_id=str(membership.id), payload={"employee_id": str(employee_id)}))
    await access.db.commit()
    await access.db.refresh(membership)
    return PensionMembershipRead.model_validate(membership)


@router.post("/memberships/{employee_id}/re-enrol", response_model=PensionMembershipRead)
async def re_enrol(employee_id: UUID, access: AccessContext = Depends(require_permission("pension:manage"))) -> PensionMembershipRead:
    tenant_id = await _tenant(access)
    result = await access.db.execute(select(PensionMembership).where(PensionMembership.tenant_id == tenant_id, PensionMembership.employee_id == employee_id).order_by(PensionMembership.created_at.desc()))
    membership = result.scalars().first()
    if membership is None or membership.status != "opted_out":
        raise HTTPException(status_code=409, detail="Only an opted-out membership can be re-enrolled")
    today = date.today()
    last_cycle = membership.last_reenrolment_date or membership.opt_out_date or membership.enrolment_date
    if today < _add_years(last_cycle, 3):
        raise HTTPException(status_code=409, detail="Cyclical re-enrolment is not yet due")
    membership.status = "active"
    membership.enrolment_date = today
    membership.last_reenrolment_date = today
    membership.opt_out_deadline = today + timedelta(days=30)
    membership.opt_out_date = None
    access.db.add(build_notice(tenant_id=tenant_id, employee_id=employee_id, notice_type="re_enrolment", worker_category="eligible_jobholder", trigger_date=today))
    access.db.add(AuditLog(actor_user_id=access.user.id, event_type="pension.membership_re_enrolled", entity_type="pension_membership", entity_id=str(membership.id), payload={"employee_id": str(employee_id)}))
    await access.db.commit()
    await access.db.refresh(membership)
    return PensionMembershipRead.model_validate(membership)


@router.post("/postponements", response_model=PensionPostponementRead, status_code=status.HTTP_201_CREATED)
async def create_postponement(payload: PensionPostponementCreate, access: AccessContext = Depends(require_permission("pension:manage"))) -> PensionPostponementRead:
    tenant_id = await _tenant(access)
    employee = await access.db.get(Employee, payload.employee_id)
    scheme = await access.db.get(PensionScheme, payload.scheme_id)
    if employee is None or scheme is None or employee.tenant_id != tenant_id or scheme.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Employee or pension scheme not found")
    postponement = PensionPostponement(**payload.model_dump(), tenant_id=tenant_id, created_by_user_id=access.user.id)
    access.db.add(postponement)
    try:
        await access.db.flush()
        access.db.add(build_notice(tenant_id=tenant_id, employee_id=employee.id, notice_type="postponement", worker_category="eligible_jobholder", trigger_date=postponement.start_date))
        access.db.add(AuditLog(actor_user_id=access.user.id, event_type="pension.postponement_created", entity_type="pension_postponement", entity_id=str(postponement.id), payload={"employee_id": str(employee.id), "deferral_date": postponement.deferral_date.isoformat()}))
        await access.db.commit()
        await access.db.refresh(postponement)
    except IntegrityError as exc:
        await access.db.rollback()
        raise HTTPException(status_code=409, detail="A postponement already exists for this deferral date") from exc
    return PensionPostponementRead.model_validate(postponement)


@router.get("/postponements", response_model=list[PensionPostponementRead])
async def list_postponements(employee_id: UUID | None = None, access: AccessContext = Depends(require_permission("pension:read"))) -> list[PensionPostponementRead]:
    tenant_id = await _tenant(access)
    stmt = select(PensionPostponement).where(PensionPostponement.tenant_id == tenant_id).order_by(PensionPostponement.created_at.desc())
    if employee_id is not None:
        stmt = stmt.where(PensionPostponement.employee_id == employee_id)
    result = await access.db.execute(stmt.limit(500))
    return [PensionPostponementRead.model_validate(item) for item in result.scalars().all()]


@router.get("/contributions", response_model=list[PensionContributionRead])
async def list_contributions(pay_run_id: UUID | None = None, access: AccessContext = Depends(require_permission("pension:read"))) -> list[PensionContributionRead]:
    tenant_id = await _tenant(access)
    stmt = select(PensionContribution).where(PensionContribution.tenant_id == tenant_id).order_by(PensionContribution.created_at.desc())
    if pay_run_id is not None:
        stmt = stmt.where(PensionContribution.pay_run_id == pay_run_id)
    result = await access.db.execute(stmt.limit(500))
    return [PensionContributionRead.model_validate(item) for item in result.scalars().all()]


@router.post("/submissions", response_model=PensionSubmissionRead, status_code=status.HTTP_201_CREATED)
async def create_submission(
    payload: PensionSubmissionCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    access: AccessContext = Depends(require_permission("pension:submit")),
) -> PensionSubmissionRead:
    tenant_id = await _tenant(access)
    key = (idempotency_key or f"m9:{payload.scheme_id}:{payload.pay_run_id}").strip()
    if not key:
        raise HTTPException(status_code=400, detail="Idempotency-Key cannot be empty")
    scheme = await access.db.get(PensionScheme, payload.scheme_id)
    pay_run = await access.db.get(PayrollRun, payload.pay_run_id)
    if scheme is None or pay_run is None or scheme.tenant_id != tenant_id or pay_run.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Pension scheme or pay run not found")
    existing = await access.db.execute(select(PensionSubmissionBatch).where(PensionSubmissionBatch.tenant_id == tenant_id, PensionSubmissionBatch.scheme_id == scheme.id, PensionSubmissionBatch.idempotency_key == key))
    batch = existing.scalar_one_or_none()
    if batch is not None:
        if batch.pay_run_id != pay_run.id:
            raise HTTPException(status_code=409, detail="Idempotency-Key was already used for a different pay run")
        return PensionSubmissionRead.model_validate(batch)
    provider_payload = await contribution_payload(access.db, tenant_id, scheme.id, pay_run.id)
    payload_hash = sha256(json.dumps(provider_payload, sort_keys=True).encode()).hexdigest()
    try:
        adapter = adapter_for(scheme, dry_run=payload.dry_run)
        result = await adapter.submit(provider_payload)
        batch = PensionSubmissionBatch(tenant_id=tenant_id, scheme_id=scheme.id, pay_run_id=pay_run.id, status=result.status, idempotency_key=key, payload_hash=payload_hash, provider_reference=result.provider_reference, response_evidence=result.evidence, created_by_user_id=access.user.id)
        access.db.add(batch)
        await access.db.flush()
        access.db.add(PensionSubmissionEvent(tenant_id=tenant_id, batch_id=batch.id, event_type="submitted", status=result.status, payload=result.evidence, created_at=datetime.now(UTC)))
        access.db.add(AuditLog(actor_user_id=access.user.id, event_type="pension.submission_created", entity_type="pension_submission_batch", entity_id=str(batch.id), payload={"scheme_id": str(scheme.id), "pay_run_id": str(pay_run.id), "dry_run": payload.dry_run}))
        await access.db.commit()
        await access.db.refresh(batch)
    except ValueError as exc:
        await access.db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IntegrityError as exc:
        await access.db.rollback()
        existing_result = await access.db.execute(select(PensionSubmissionBatch).where(PensionSubmissionBatch.tenant_id == tenant_id, PensionSubmissionBatch.scheme_id == scheme.id, PensionSubmissionBatch.idempotency_key == key))
        existing_batch = existing_result.scalar_one_or_none()
        if existing_batch is None:
            raise HTTPException(status_code=409, detail="Pension submission could not be persisted") from exc
        if existing_batch.pay_run_id != pay_run.id:
            raise HTTPException(status_code=409, detail="Idempotency-Key was already used for a different pay run") from exc
        batch = existing_batch
    return PensionSubmissionRead.model_validate(batch)


@router.get("/notices", response_model=list[PensionNoticeRead])
async def list_notices(employee_id: UUID | None = None, access: AccessContext = Depends(require_permission("pension:read"))) -> list[PensionNoticeRead]:
    tenant_id = await _tenant(access)
    stmt = select(PensionNotice).where(PensionNotice.tenant_id == tenant_id).order_by(PensionNotice.due_date)
    if employee_id is not None:
        stmt = stmt.where(PensionNotice.employee_id == employee_id)
    result = await access.db.execute(stmt.limit(500))
    return [PensionNoticeRead.model_validate(item) for item in result.scalars().all()]


@router.get("/notices/overdue", response_model=list[PensionNoticeOverdueRead])
async def overdue_notices(access: AccessContext = Depends(require_permission("pension:read"))) -> list[PensionNoticeOverdueRead]:
    tenant_id = await _tenant(access)
    today = date.today()
    result = await access.db.execute(
        select(PensionNotice).where(PensionNotice.tenant_id == tenant_id, PensionNotice.status == "pending", PensionNotice.due_date < today).order_by(PensionNotice.due_date).limit(500)
    )
    return [PensionNoticeOverdueRead(**PensionNoticeRead.model_validate(item).model_dump(), days_overdue=(today - item.due_date).days) for item in result.scalars().all()]


@router.post("/notices/{notice_id}/issue", response_model=PensionNoticeRead)
async def issue_pension_notice(notice_id: UUID, access: AccessContext = Depends(require_permission("pension:manage"))) -> PensionNoticeRead:
    tenant_id = await _tenant(access)
    notice = await access.db.get(PensionNotice, notice_id)
    if notice is None or notice.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Pension notice not found")
    await issue_notice(access.db, notice, access.user.id)
    await access.db.commit()
    await access.db.refresh(notice)
    return PensionNoticeRead.model_validate(notice)
