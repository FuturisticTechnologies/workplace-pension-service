"""Milestone 8 statutory payment administration endpoints."""
from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.idempotency import complete_idempotency_reservation, lookup_idempotency_key
from app.core.rbac import AccessContext, require_permission
from app.core.statutory_payments import (
    M8_RULE_VERSION,
    SSP_RULE_CHANGE_DATE,
    evaluate_claim,
    list_rates,
    rate_for,
    recovery_policy,
    schedule_for_claim,
)
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.statutory_payments import (
    SicknessAbsenceEpisode,
    StatutoryPaymentAllocation,
    StatutoryPaymentClaim,
)
from app.schemas.statutory_payments import (
    SicknessAbsenceCreate,
    SicknessAbsenceRead,
    StatutoryPaymentAllocationRead,
    StatutoryPaymentClaimCreate,
    StatutoryPaymentClaimRead,
    StatutoryPaymentClaimUpdate,
    StatutoryPaymentEligibilityRead,
    StatutoryPaymentRateRead,
    StatutoryPaymentRejection,
    StatutoryPaymentScheduleRead,
)

router = APIRouter()


@router.get("/rates", response_model=list[StatutoryPaymentRateRead])
async def get_statutory_payment_rates(
    tax_year: int | None = None,
    access: AccessContext = Depends(require_permission("statutory:read")),
) -> list[StatutoryPaymentRateRead]:
    return [StatutoryPaymentRateRead.model_validate(item) for item in await list_rates(access.db, tax_year)]


@router.get("/claims", response_model=list[StatutoryPaymentClaimRead])
async def list_statutory_payment_claims(
    employee_id: UUID | None = None,
    payment_type: str | None = None,
    status_filter: str | None = None,
    access: AccessContext = Depends(require_permission("statutory:read")),
) -> list[StatutoryPaymentClaimRead]:
    query = select(StatutoryPaymentClaim).where(
        StatutoryPaymentClaim.tenant_id == access.tenant_id
    )
    if employee_id:
        query = query.where(StatutoryPaymentClaim.employee_id == employee_id)
    if payment_type:
        query = query.where(StatutoryPaymentClaim.payment_type == payment_type.upper())
    if status_filter:
        query = query.where(StatutoryPaymentClaim.status == status_filter)
    query = query.order_by(StatutoryPaymentClaim.created_at.desc())
    result = await access.db.execute(query)
    return [StatutoryPaymentClaimRead.model_validate(item) for item in result.scalars().all()]


@router.post("/claims", response_model=StatutoryPaymentClaimRead, status_code=status.HTTP_201_CREATED)
async def create_statutory_payment_claim(
    payload: StatutoryPaymentClaimCreate,
    request: Request,
    access: AccessContext = Depends(require_permission("statutory:write")),
) -> StatutoryPaymentClaimRead:
    employee_result = await access.db.execute(
        select(Employee)
        .where(
            Employee.id == payload.employee_id,
            Employee.tenant_id == access.tenant_id,
        )
        .with_for_update()
    )
    employee = employee_result.scalar_one_or_none()
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    cached, reservation = await lookup_idempotency_key(
        access.db, request, payload, tenant_id=access.tenant_id
    )
    if cached is not None:
        return StatutoryPaymentClaimRead.model_validate(cached)
    active_claims_result = await access.db.execute(
        select(StatutoryPaymentClaim).where(
            StatutoryPaymentClaim.tenant_id == access.tenant_id,
            StatutoryPaymentClaim.employee_id == payload.employee_id,
            StatutoryPaymentClaim.payment_type == payload.payment_type,
            StatutoryPaymentClaim.status.in_(
                ["draft", "eligible", "ineligible", "approved"]
            ),
        )
    )
    new_end = payload.claim_end_date or date.max
    for existing_claim in active_claims_result.scalars().all():
        existing_end = existing_claim.claim_end_date or date.max
        if (
            existing_claim.claim_start_date <= new_end
            and payload.claim_start_date <= existing_end
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active statutory claim overlaps an existing claim for this employee",
            )
    claim = StatutoryPaymentClaim(
        tenant_id=access.tenant_id,
        employee_id=payload.employee_id,
        tax_year=payload.tax_year,
        payment_type=payload.payment_type,
        status="draft",
        claim_start_date=payload.claim_start_date,
        claim_end_date=payload.claim_end_date,
        due_date=payload.due_date,
        event_date=payload.event_date,
        intended_start_date=payload.intended_start_date,
        requested_weeks=payload.requested_weeks,
        replaces_contract_pay=payload.replaces_contract_pay,
        relationship_type=payload.relationship_type,
        qualifying_weekdays=payload.qualifying_weekdays,
        evidence_reference=payload.evidence_reference,
        no_evidence_required=payload.no_evidence_required,
        rule_version=M8_RULE_VERSION,
        created_by_user_id=access.user.id,
    )
    access.db.add(claim)
    try:
        await access.db.flush()
    except IntegrityError as exc:
        await access.db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A statutory payment claim already exists for this employee and start date",
        ) from exc
    if payload.payment_type == "SSP":
        access.db.add(
            SicknessAbsenceEpisode(
                tenant_id=access.tenant_id,
                claim_id=claim.id,
                employee_id=payload.employee_id,
                first_sick_date=payload.claim_start_date,
                last_sick_date=payload.claim_end_date,
                qualifying_weekdays=payload.qualifying_weekdays,
                started_before_2026_04_06=payload.claim_start_date < SSP_RULE_CHANGE_DATE,
                fit_note_reference=payload.evidence_reference,
            )
        )
    access.db.add(
        AuditLog(
            actor_user_id=access.user.id,
            event_type="statutory.claim.created",
            entity_type="statutory_payment_claim",
            entity_id=str(claim.id),
            payload={
                "payment_type": claim.payment_type,
                "employee_id": str(claim.employee_id),
                "tax_year": claim.tax_year,
            },
        )
    )
    await access.db.flush()
    response = StatutoryPaymentClaimRead.model_validate(claim)
    if reservation is not None:
        complete_idempotency_reservation(reservation, response.model_dump(mode="json"), status_code=201)
    await access.db.commit()
    return response


@router.get("/claims/{claim_id}", response_model=StatutoryPaymentClaimRead)
async def get_statutory_payment_claim(
    claim_id: UUID,
    access: AccessContext = Depends(require_permission("statutory:read")),
) -> StatutoryPaymentClaimRead:
    return StatutoryPaymentClaimRead.model_validate(await _claim_for_access(access, claim_id))


@router.put("/claims/{claim_id}", response_model=StatutoryPaymentClaimRead)
async def update_statutory_payment_claim(
    claim_id: UUID,
    payload: StatutoryPaymentClaimUpdate,
    access: AccessContext = Depends(require_permission("statutory:write")),
) -> StatutoryPaymentClaimRead:
    claim = await _claim_for_access(access, claim_id)
    if claim.status == "approved":
        raise HTTPException(status_code=409, detail="Approved statutory claims cannot be edited")
    await access.db.execute(
        select(Employee.id)
        .where(
            Employee.id == claim.employee_id,
            Employee.tenant_id == access.tenant_id,
        )
        .with_for_update()
    )
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(claim, key, value)
    if claim.claim_end_date and claim.claim_end_date < claim.claim_start_date:
        raise HTTPException(status_code=422, detail="Claim end date must be on or after claim start date")
    if claim.claim_end_date and claim.claim_end_date > date(claim.tax_year + 1, 4, 5):
        raise HTTPException(
            status_code=422,
            detail="Claim end date cannot exceed the selected tax year",
        )
    if claim.intended_start_date and claim.intended_start_date < claim.claim_start_date:
        raise HTTPException(
            status_code=422,
            detail="Intended payment start cannot be before claim start date",
        )
    active_claims_result = await access.db.execute(
        select(StatutoryPaymentClaim).where(
            StatutoryPaymentClaim.tenant_id == access.tenant_id,
            StatutoryPaymentClaim.employee_id == claim.employee_id,
            StatutoryPaymentClaim.payment_type == claim.payment_type,
            StatutoryPaymentClaim.id != claim.id,
            StatutoryPaymentClaim.status.in_(
                ["draft", "eligible", "ineligible", "approved"]
            ),
        )
    )
    new_end = claim.claim_end_date or date.max
    for existing_claim in active_claims_result.scalars().all():
        existing_end = existing_claim.claim_end_date or date.max
        if (
            existing_claim.claim_start_date <= new_end
            and claim.claim_start_date <= existing_end
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active statutory claim overlaps an existing claim for this employee",
            )
    if claim.payment_type == "SSP":
        absence_result = await access.db.execute(
            select(SicknessAbsenceEpisode)
            .where(
                SicknessAbsenceEpisode.claim_id == claim.id,
                SicknessAbsenceEpisode.tenant_id == access.tenant_id,
            )
            .order_by(SicknessAbsenceEpisode.created_at)
        )
        absences = list(absence_result.scalars().all())
        if len(absences) > 1 and "claim_end_date" in payload.model_fields_set:
            raise HTTPException(
                status_code=422,
                detail="Update SSP absence episodes individually when a claim has multiple episodes",
            )
        if len(absences) == 1:
            absences[0].last_sick_date = claim.claim_end_date
            absences[0].fit_note_reference = claim.evidence_reference
    claim.status = "draft"
    claim.eligibility_result = {}
    claim.eligibility_reason = None
    access.db.add(
        AuditLog(
            actor_user_id=access.user.id,
            event_type="statutory.claim.updated",
            entity_type="statutory_payment_claim",
            entity_id=str(claim.id),
            payload={"changed_fields": sorted(payload.model_dump(exclude_unset=True))},
        )
    )
    await access.db.commit()
    await access.db.refresh(claim)
    return StatutoryPaymentClaimRead.model_validate(claim)


@router.post("/claims/{claim_id}/absence", response_model=SicknessAbsenceRead)
async def add_sickness_absence_episode(
    claim_id: UUID,
    payload: SicknessAbsenceCreate,
    access: AccessContext = Depends(require_permission("statutory:write")),
) -> SicknessAbsenceRead:
    claim = await _claim_for_access(access, claim_id)
    if claim.payment_type != "SSP":
        raise HTTPException(status_code=422, detail="Absence episodes are only valid for SSP")
    if claim.status == "approved":
        raise HTTPException(status_code=409, detail="Approved statutory claims cannot be amended")
    if payload.linked_episode_id:
        linked = await access.db.get(SicknessAbsenceEpisode, payload.linked_episode_id)
        if (
            linked is None
            or linked.tenant_id != access.tenant_id
            or linked.claim_id != claim.id
        ):
            raise HTTPException(status_code=422, detail="linked_episode_id must belong to this SSP claim")
    weekdays = payload.qualifying_weekdays or claim.qualifying_weekdays
    episode = SicknessAbsenceEpisode(
        tenant_id=access.tenant_id,
        claim_id=claim.id,
        employee_id=claim.employee_id,
        first_sick_date=payload.first_sick_date,
        last_sick_date=payload.last_sick_date,
        qualifying_weekdays=weekdays,
        linked_episode_id=payload.linked_episode_id,
        started_before_2026_04_06=payload.first_sick_date < SSP_RULE_CHANGE_DATE,
        fit_note_reference=payload.fit_note_reference,
        evidence_received_date=payload.evidence_received_date,
    )
    access.db.add(episode)
    await access.db.flush()
    existing_episodes = await access.db.execute(
        select(SicknessAbsenceEpisode).where(SicknessAbsenceEpisode.claim_id == claim.id)
    )
    episodes = list(existing_episodes.scalars().all())
    claim.claim_start_date = min(item.first_sick_date for item in episodes)
    claim.claim_end_date = (
        None
        if any(item.last_sick_date is None for item in episodes)
        else max(item.last_sick_date for item in episodes if item.last_sick_date is not None)
    )
    claim.qualifying_weekdays = sorted(
        {
            weekday
            for item in episodes
            for weekday in (item.qualifying_weekdays or claim.qualifying_weekdays)
        }
    )
    claim.status = "draft"
    claim.eligibility_result = {}
    claim.eligibility_reason = None
    access.db.add(
        AuditLog(
            actor_user_id=access.user.id,
            event_type="statutory.absence.created",
            entity_type="sickness_absence_episode",
            entity_id=str(episode.id),
            payload={"claim_id": str(claim.id), "first_sick_date": episode.first_sick_date.isoformat()},
        )
    )
    await access.db.commit()
    await access.db.refresh(episode)
    return SicknessAbsenceRead.model_validate(episode)


@router.get("/claims/{claim_id}/absence", response_model=list[SicknessAbsenceRead])
async def list_sickness_absence_episodes(
    claim_id: UUID,
    access: AccessContext = Depends(require_permission("statutory:read")),
) -> list[SicknessAbsenceRead]:
    claim = await _claim_for_access(access, claim_id)
    if claim.payment_type != "SSP":
        raise HTTPException(status_code=422, detail="Absence episodes are only valid for SSP")
    result = await access.db.execute(
        select(SicknessAbsenceEpisode)
        .where(
            SicknessAbsenceEpisode.claim_id == claim.id,
            SicknessAbsenceEpisode.tenant_id == access.tenant_id,
        )
        .order_by(SicknessAbsenceEpisode.first_sick_date)
    )
    return [SicknessAbsenceRead.model_validate(item) for item in result.scalars().all()]


@router.post("/claims/{claim_id}/eligibility", response_model=StatutoryPaymentEligibilityRead)
async def assess_statutory_payment_claim(
    claim_id: UUID,
    access: AccessContext = Depends(require_permission("statutory:write")),
) -> StatutoryPaymentEligibilityRead:
    claim = await _claim_for_access(access, claim_id)
    if claim.status == "approved":
        raise HTTPException(status_code=409, detail="Approved statutory claims cannot be reassessed")
    eligible, reason, evidence = await evaluate_claim(access.db, claim)
    claim.eligibility_result = evidence
    claim.eligibility_reason = reason
    claim.status = "eligible" if eligible else "ineligible"
    access.db.add(
        AuditLog(
            actor_user_id=access.user.id,
            event_type="statutory.claim.assessed",
            entity_type="statutory_payment_claim",
            entity_id=str(claim.id),
            payload={"eligible": eligible, "reason": reason},
        )
    )
    await access.db.commit()
    await access.db.refresh(claim)
    return StatutoryPaymentEligibilityRead(
        claim=StatutoryPaymentClaimRead.model_validate(claim),
        eligible=eligible,
        reason=reason,
        evidence=evidence,
    )


@router.post("/claims/{claim_id}/approve", response_model=StatutoryPaymentClaimRead)
async def approve_statutory_payment_claim(
    claim_id: UUID,
    access: AccessContext = Depends(require_permission("statutory:approve")),
) -> StatutoryPaymentClaimRead:
    claim = await _claim_for_access(access, claim_id)
    if claim.status == "rejected":
        raise HTTPException(
            status_code=409,
            detail="Rejected statutory claims must be updated before they can be approved",
        )
    eligible, reason, evidence = await evaluate_claim(access.db, claim)
    if not eligible:
        raise HTTPException(status_code=422, detail=reason)
    claim.status = "approved"
    claim.eligibility_result = evidence
    claim.eligibility_reason = reason
    claim.approved_by_user_id = access.user.id
    claim.approved_at = datetime.now(UTC)
    access.db.add(
        AuditLog(
            actor_user_id=access.user.id,
            event_type="statutory.claim.approved",
            entity_type="statutory_payment_claim",
            entity_id=str(claim.id),
            payload={"payment_type": claim.payment_type, "reason": reason},
        )
    )
    await access.db.commit()
    await access.db.refresh(claim)
    return StatutoryPaymentClaimRead.model_validate(claim)


@router.post("/claims/{claim_id}/reject", response_model=StatutoryPaymentClaimRead)
async def reject_statutory_payment_claim(
    claim_id: UUID,
    payload: StatutoryPaymentRejection | None = None,
    access: AccessContext = Depends(require_permission("statutory:approve")),
) -> StatutoryPaymentClaimRead:
    claim = await _claim_for_access(access, claim_id)
    if claim.status == "approved":
        raise HTTPException(
            status_code=409,
            detail="Approved statutory claims cannot be rejected after payroll allocation",
        )
    claim.status = "rejected"
    claim.eligibility_reason = payload.reason if payload is not None else "Rejected by payroll approver"
    access.db.add(
        AuditLog(
            actor_user_id=access.user.id,
            event_type="statutory.claim.rejected",
            entity_type="statutory_payment_claim",
            entity_id=str(claim.id),
            payload={"payment_type": claim.payment_type, "reason": claim.eligibility_reason},
        )
    )
    await access.db.commit()
    await access.db.refresh(claim)
    return StatutoryPaymentClaimRead.model_validate(claim)


@router.get("/claims/{claim_id}/schedule", response_model=StatutoryPaymentScheduleRead)
async def get_statutory_payment_schedule(
    claim_id: UUID,
    access: AccessContext = Depends(require_permission("statutory:read")),
) -> StatutoryPaymentScheduleRead:
    claim = await _claim_for_access(access, claim_id)
    eligible, reason, _evidence = await evaluate_claim(access.db, claim)
    weeks = await schedule_for_claim(access.db, claim) if eligible else []
    total = sum((Decimal(row["weekly_rate"]) for row in weeks), Decimal("0.00"))
    rate = await rate_for(
        access.db,
        claim.tax_year,
        claim.payment_type,
        claim.intended_start_date or claim.claim_start_date,
    )
    recovery_percentage, compensation_percentage, _relief_claimed = await recovery_policy(
        access.db, claim.tenant_id, rate
    )
    return StatutoryPaymentScheduleRead(
        claim_id=claim.id,
        payment_type=claim.payment_type,
        eligible=eligible,
        reason=reason,
        weeks=weeks,
        total_amount=total,
        total_recoverable=(total * recovery_percentage).quantize(Decimal("0.01")),
        total_compensation=(total * compensation_percentage).quantize(Decimal("0.01")),
    )


@router.get("/allocations", response_model=list[StatutoryPaymentAllocationRead])
async def list_statutory_payment_allocations(
    pay_run_id: UUID | None = None,
    employee_id: UUID | None = None,
    access: AccessContext = Depends(require_permission("statutory:read")),
) -> list[StatutoryPaymentAllocationRead]:
    query = select(StatutoryPaymentAllocation).where(
        StatutoryPaymentAllocation.tenant_id == access.tenant_id
    )
    if pay_run_id:
        query = query.where(StatutoryPaymentAllocation.pay_run_id == pay_run_id)
    if employee_id:
        query = query.where(StatutoryPaymentAllocation.employee_id == employee_id)
    result = await access.db.execute(query.order_by(StatutoryPaymentAllocation.created_at.desc()))
    return [StatutoryPaymentAllocationRead.model_validate(item) for item in result.scalars().all()]


@router.get("/pay-runs/{pay_run_id}/allocations", response_model=list[StatutoryPaymentAllocationRead])
async def list_pay_run_statutory_allocations(
    pay_run_id: UUID,
    access: AccessContext = Depends(require_permission("payroll:read")),
) -> list[StatutoryPaymentAllocationRead]:
    query = select(StatutoryPaymentAllocation).where(
        StatutoryPaymentAllocation.tenant_id == access.tenant_id,
        StatutoryPaymentAllocation.pay_run_id == pay_run_id,
    )
    result = await access.db.execute(query.order_by(StatutoryPaymentAllocation.employee_id))
    return [StatutoryPaymentAllocationRead.model_validate(item) for item in result.scalars().all()]


async def _claim_for_access(access: AccessContext, claim_id: UUID) -> StatutoryPaymentClaim:
    claim = await access.db.get(StatutoryPaymentClaim, claim_id)
    if claim is None or claim.tenant_id != access.tenant_id:
        raise HTTPException(status_code=404, detail="Statutory payment claim not found")
    return claim


async def _absence_for_claim(access: AccessContext, claim_id: UUID) -> SicknessAbsenceEpisode | None:
    result = await access.db.execute(
        select(SicknessAbsenceEpisode)
        .where(
            SicknessAbsenceEpisode.claim_id == claim_id,
            SicknessAbsenceEpisode.tenant_id == access.tenant_id,
        )
        .order_by(SicknessAbsenceEpisode.created_at)
        .limit(1)
    )
    return result.scalar_one_or_none()
