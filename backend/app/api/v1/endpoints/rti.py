"""HMRC RTI FPS/EPS endpoints."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.database import set_tenant_context
from app.core.idempotency import (
    complete_idempotency_reservation,
    lookup_idempotency_key,
)
from app.core.rbac import AccessContext, require_permission
from app.core.rti_encryption import encrypt_rti_xml_payload, is_encrypted_rti_xml_payload
from app.core.rti_eps import (
    assess_eps_readiness,
    create_eps_submission_draft,
    validate_eps_submission,
)
from app.core.rti_fps import (
    _record_audit_log,
    assess_fps_readiness,
    create_fps_correction_draft,
    create_fps_submission_draft,
    submit_submission,
    validate_submission,
)
from app.core.rti_reconciliation import (
    list_reconciliation_items,
    poll_submission_status,
    resolve_reconciliation_item,
)
from app.core.rti_retry import (
    list_retry_jobs,
    process_retry_jobs,
    queue_retry_for_submission,
)
from app.core.tenancy import resolve_tenant_id
from app.models.employee import Employee
from app.models.rti import (
    EmployeeRtiProfile,
    HmrcConnection,
    RtiEpsDetail,
    RtiSubmission,
    RtiSubmissionAttempt,
    RtiSubmissionEvent,
)
from app.schemas.rti import (
    EmployeeRtiProfileRead,
    EmployeeRtiProfileRow,
    EmployeeRtiProfileUpsert,
    EpsDraftCreate,
    EpsReadinessRead,
    FpsDraftCreate,
    HmrcConnectionRead,
    HmrcConnectionUpsert,
    HmrcEnvironment,
    RtiCorrectionDraftCreate,
    RtiEnvelopeEncryptionSweepRead,
    RtiEpsDetailRead,
    RtiPollRequest,
    RtiReadinessRead,
    RtiReconciliationItemRead,
    RtiReconciliationResolve,
    RtiRetryJobRead,
    RtiRetryProcessRead,
    RtiRetryProcessRequest,
    RtiRetryRequest,
    RtiSubmissionAttemptRead,
    RtiSubmissionEventRead,
    RtiSubmissionRead,
    RtiSubmitRequest,
)

router = APIRouter()


def _mask_national_insurance_number(value: str | None) -> str:
    if not value:
        return "-"
    normalized = value.replace(" ", "").upper()
    if len(normalized) <= 4:
        return "***"
    return f"***{normalized[-4:]}"


async def _tenant_for_request(
    access: AccessContext,
    requested_tenant_id: UUID | None,
) -> UUID:
    tenant_id = requested_tenant_id or access.tenant_id
    if tenant_id != access.tenant_id and not access.user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied for requested tenant",
        )
    await set_tenant_context(
        access.db,
        tenant_id,
        is_superuser=access.user.is_superuser,
    )
    return await resolve_tenant_id(access.db, tenant_id)


@router.get("/hmrc-connection", response_model=HmrcConnectionRead | None)
async def get_hmrc_connection(
    environment: HmrcEnvironment = "sandbox",
    access: AccessContext = Depends(require_permission("rti:read")),
    tenant_id: UUID | None = None,
) -> HmrcConnectionRead | None:
    resolved_tenant_id = await _tenant_for_request(access, tenant_id)
    result = await access.db.execute(
        select(HmrcConnection).where(
            HmrcConnection.tenant_id == resolved_tenant_id,
            HmrcConnection.environment == environment,
        )
    )
    connection = result.scalar_one_or_none()
    return None if connection is None else HmrcConnectionRead.model_validate(connection)


@router.put("/hmrc-connection", response_model=HmrcConnectionRead)
async def upsert_hmrc_connection(
    payload: HmrcConnectionUpsert,
    access: AccessContext = Depends(require_permission("hmrc:manage")),
    tenant_id: UUID | None = None,
) -> HmrcConnectionRead:
    resolved_tenant_id = await _tenant_for_request(access, tenant_id)
    result = await access.db.execute(
        select(HmrcConnection).where(
            HmrcConnection.tenant_id == resolved_tenant_id,
            HmrcConnection.environment == payload.environment,
        )
    )
    connection = result.scalar_one_or_none()
    data = payload.model_dump()
    if connection is None:
        connection = HmrcConnection(tenant_id=resolved_tenant_id, **data)
        access.db.add(connection)
    else:
        for key, value in data.items():
            setattr(connection, key, value)
    await access.db.commit()
    await access.db.refresh(connection)
    return HmrcConnectionRead.model_validate(connection)


@router.get("/employee-profiles", response_model=list[EmployeeRtiProfileRow])
async def list_employee_rti_profiles(
    access: AccessContext = Depends(require_permission("rti:read")),
    tenant_id: UUID | None = None,
) -> list[EmployeeRtiProfileRow]:
    resolved_tenant_id = await _tenant_for_request(access, tenant_id)
    employees_result = await access.db.execute(
        select(Employee)
        .where(Employee.tenant_id == resolved_tenant_id)
        .order_by(Employee.employee_number)
    )
    employees = list(employees_result.scalars().all())
    profiles_result = await access.db.execute(
        select(EmployeeRtiProfile).where(EmployeeRtiProfile.tenant_id == resolved_tenant_id)
    )
    profiles = {profile.employee_id: profile for profile in profiles_result.scalars().all()}
    return [
        EmployeeRtiProfileRow(
            employee_id=employee.id,
            employee_number=employee.employee_number,
            employee_name=f"{employee.first_name} {employee.last_name}",
            national_insurance_number_mask=_mask_national_insurance_number(
                employee.national_insurance_number
            ),
            profile=(
                EmployeeRtiProfileRead.model_validate(profiles[employee.id])
                if employee.id in profiles
                else None
            ),
        )
        for employee in employees
    ]


@router.put("/employee-profiles/{employee_id}", response_model=EmployeeRtiProfileRead)
async def upsert_employee_rti_profile(
    employee_id: UUID,
    payload: EmployeeRtiProfileUpsert,
    access: AccessContext = Depends(require_permission("rti:submit")),
    tenant_id: UUID | None = None,
) -> EmployeeRtiProfileRead:
    resolved_tenant_id = await _tenant_for_request(access, tenant_id)
    employee = await access.db.get(Employee, employee_id)
    if employee is None or employee.tenant_id != resolved_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found for tenant",
        )
    result = await access.db.execute(
        select(EmployeeRtiProfile).where(EmployeeRtiProfile.employee_id == employee_id)
    )
    profile = result.scalar_one_or_none()
    data = payload.model_dump()
    if not data.get("payroll_id"):
        data["payroll_id"] = employee.employee_number
    if profile is None:
        profile = EmployeeRtiProfile(
            tenant_id=resolved_tenant_id,
            employee_id=employee_id,
            **data,
        )
        access.db.add(profile)
    else:
        for key, value in data.items():
            setattr(profile, key, value)
    try:
        await access.db.commit()
    except IntegrityError as exc:
        await access.db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payroll ID already exists for this tenant",
        ) from exc
    await access.db.refresh(profile)
    return EmployeeRtiProfileRead.model_validate(profile)


@router.get("/readiness/pay-runs/{pay_run_id}", response_model=RtiReadinessRead)
async def get_fps_readiness(
    pay_run_id: UUID,
    late_reporting_reason: str | None = None,
    access: AccessContext = Depends(require_permission("rti:read")),
) -> RtiReadinessRead:
    return await assess_fps_readiness(
        access.db,
        access.tenant_id,
        pay_run_id,
        late_reporting_reason=late_reporting_reason,
    )


@router.post(
    "/fps/pay-runs/{pay_run_id}/draft",
    response_model=RtiSubmissionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_fps_draft(
    pay_run_id: UUID,
    payload: FpsDraftCreate,
    request: Request,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiSubmissionRead:
    cached, reservation = await lookup_idempotency_key(
        access.db,
        request,
        payload,
        tenant_id=access.tenant_id,
    )
    if cached is not None:
        return RtiSubmissionRead.model_validate(cached)

    try:
        submission = await create_fps_submission_draft(
            access.db,
            access.tenant_id,
            pay_run_id,
            payload,
            created_by_user_id=access.user.id,
        )
        response = RtiSubmissionRead.model_validate(submission)
        if reservation is not None:
            complete_idempotency_reservation(
                reservation,
                response.model_dump(mode="json"),
                status_code=status.HTTP_201_CREATED,
            )
        await access.db.commit()
    except IntegrityError as exc:
        await access.db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="RTI FPS submission already exists for this pay run",
        ) from exc
    return response


@router.post("/eps/readiness", response_model=EpsReadinessRead)
async def get_eps_readiness(
    payload: EpsDraftCreate,
    access: AccessContext = Depends(require_permission("rti:read")),
) -> EpsReadinessRead:
    return await assess_eps_readiness(access.db, access.tenant_id, payload)


@router.post(
    "/eps/draft",
    response_model=RtiSubmissionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_eps_draft(
    payload: EpsDraftCreate,
    request: Request,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiSubmissionRead:
    cached, reservation = await lookup_idempotency_key(
        access.db,
        request,
        payload,
        tenant_id=access.tenant_id,
    )
    if cached is not None:
        return RtiSubmissionRead.model_validate(cached)

    try:
        submission = await create_eps_submission_draft(
            access.db,
            access.tenant_id,
            payload,
            created_by_user_id=access.user.id,
        )
        response = RtiSubmissionRead.model_validate(submission)
        if reservation is not None:
            complete_idempotency_reservation(
                reservation,
                response.model_dump(mode="json"),
                status_code=status.HTTP_201_CREATED,
            )
        await access.db.commit()
    except IntegrityError as exc:
        await access.db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="RTI EPS submission already exists for this tax period",
        ) from exc
    return response


@router.post("/submissions/{submission_id}/validate", response_model=RtiSubmissionRead)
async def validate_rti_submission(
    submission_id: UUID,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiSubmissionRead:
    submission = await _submission_for_access(access, submission_id)
    if submission.submission_type == "EPS":
        submission = await validate_eps_submission(
            access.db,
            submission,
            created_by_user_id=access.user.id,
        )
    else:
        submission = await validate_submission(
            access.db,
            submission,
            created_by_user_id=access.user.id,
        )
    await access.db.commit()
    return RtiSubmissionRead.model_validate(submission)


@router.post("/submissions/{submission_id}/submit", response_model=RtiSubmissionRead)
async def submit_rti_submission(
    submission_id: UUID,
    payload: RtiSubmitRequest,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiSubmissionRead:
    submission = await _submission_for_access(access, submission_id)
    submission = await submit_submission(
        access.db,
        submission,
        dry_run=payload.dry_run,
        created_by_user_id=access.user.id,
    )
    await access.db.commit()
    return RtiSubmissionRead.model_validate(submission)


@router.post(
    "/submissions/{submission_id}/correction-draft",
    response_model=RtiSubmissionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_correction_draft(
    submission_id: UUID,
    payload: RtiCorrectionDraftCreate,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiSubmissionRead:
    original = await _submission_for_access(access, submission_id)
    if original.submission_type == "FPS":
        correction = await create_fps_correction_draft(
            access.db,
            access.tenant_id,
            original,
            payload,
            created_by_user_id=access.user.id,
        )
    elif original.submission_type == "EPS":
        eps_payload = await _eps_correction_payload(access, original, payload)
        correction = await create_eps_submission_draft(
            access.db,
            access.tenant_id,
            eps_payload,
            created_by_user_id=access.user.id,
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unsupported RTI submission type",
        )
    await access.db.commit()
    return RtiSubmissionRead.model_validate(correction)


@router.post("/submissions/{submission_id}/poll", response_model=RtiSubmissionRead)
async def poll_rti_submission(
    submission_id: UUID,
    payload: RtiPollRequest,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiSubmissionRead:
    submission = await _submission_for_access(access, submission_id)
    updated = await poll_submission_status(
        access.db,
        submission,
        payload,
        created_by_user_id=access.user.id,
    )
    await access.db.commit()
    return RtiSubmissionRead.model_validate(updated)


@router.post("/submissions/{submission_id}/retry", response_model=RtiRetryJobRead)
async def queue_rti_retry(
    submission_id: UUID,
    payload: RtiRetryRequest,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiRetryJobRead:
    submission = await _submission_for_access(access, submission_id)
    job = await queue_retry_for_submission(
        access.db,
        submission,
        payload,
        created_by_user_id=access.user.id,
    )
    await access.db.commit()
    return RtiRetryJobRead.model_validate(job)


@router.get("/retry-jobs", response_model=list[RtiRetryJobRead])
async def get_rti_retry_jobs(
    access: AccessContext = Depends(require_permission("rti:read")),
    status_filter: str | None = None,
) -> list[RtiRetryJobRead]:
    jobs = await list_retry_jobs(access.db, access.tenant_id, status_filter=status_filter)
    return [RtiRetryJobRead.model_validate(job) for job in jobs]


@router.post("/retry-jobs/process", response_model=RtiRetryProcessRead)
async def process_rti_retry_jobs(
    payload: RtiRetryProcessRequest,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiRetryProcessRead:
    result = await process_retry_jobs(
        access.db,
        access.tenant_id,
        dry_run=payload.dry_run,
        limit=payload.limit,
        created_by_user_id=access.user.id,
    )
    await access.db.commit()
    return result


@router.get("/submissions", response_model=list[RtiSubmissionRead])
async def list_rti_submissions(
    access: AccessContext = Depends(require_permission("rti:read")),
    tenant_id: UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[RtiSubmissionRead]:
    resolved_tenant_id = await _tenant_for_request(access, tenant_id)
    result = await access.db.execute(
        select(RtiSubmission)
        .where(RtiSubmission.tenant_id == resolved_tenant_id)
        .order_by(RtiSubmission.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [RtiSubmissionRead.model_validate(item) for item in result.scalars().all()]


@router.post(
    "/submissions/encryption/reencrypt-legacy",
    response_model=RtiEnvelopeEncryptionSweepRead,
)
async def reencrypt_legacy_rti_envelopes(
    access: AccessContext = Depends(require_permission("rti:submit")),
    tenant_id: UUID | None = None,
    limit: int = 500,
) -> RtiEnvelopeEncryptionSweepRead:
    resolved_tenant_id = await _tenant_for_request(access, tenant_id)
    capped_limit = max(1, min(limit, 1000))
    result = await access.db.execute(
        select(RtiSubmission)
        .where(RtiSubmission.tenant_id == resolved_tenant_id)
        .order_by(RtiSubmission.created_at)
        .limit(capped_limit)
    )
    submissions = list(result.scalars().all())
    encrypted = 0
    for submission in submissions:
        if is_encrypted_rti_xml_payload(submission.xml_payload):
            continue
        submission.xml_payload = encrypt_rti_xml_payload(submission.xml_payload)
        encrypted += 1

    remaining = await access.db.execute(
        select(RtiSubmission).where(RtiSubmission.tenant_id == resolved_tenant_id)
    )
    remaining_plaintext = sum(
        1
        for submission in remaining.scalars().all()
        if not is_encrypted_rti_xml_payload(submission.xml_payload)
    )
    await _record_audit_log(
        access.db,
        resolved_tenant_id,
        event_type="rti.envelope_legacy_reencrypted",
        entity_id=f"tenant:{resolved_tenant_id}",
        actor_user_id=access.user.id,
        payload={
            "scanned": len(submissions),
            "encrypted": encrypted,
            "remaining_plaintext": remaining_plaintext,
        },
    )
    await access.db.commit()
    return RtiEnvelopeEncryptionSweepRead(
        tenant_id=resolved_tenant_id,
        scanned=len(submissions),
        encrypted=encrypted,
        remaining_plaintext=remaining_plaintext,
    )


@router.get("/submissions/{submission_id}", response_model=RtiSubmissionRead)
async def get_rti_submission(
    submission_id: UUID,
    access: AccessContext = Depends(require_permission("rti:read")),
) -> RtiSubmissionRead:
    return RtiSubmissionRead.model_validate(await _submission_for_access(access, submission_id))


@router.get("/submissions/{submission_id}/eps-detail", response_model=RtiEpsDetailRead)
async def get_rti_eps_detail(
    submission_id: UUID,
    access: AccessContext = Depends(require_permission("rti:read")),
) -> RtiEpsDetailRead:
    submission = await _submission_for_access(access, submission_id)
    if submission.submission_type != "EPS":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="EPS detail is only available for EPS submissions",
        )
    result = await access.db.execute(
        select(RtiEpsDetail).where(
            RtiEpsDetail.tenant_id == submission.tenant_id,
            RtiEpsDetail.submission_id == submission.id,
        )
    )
    detail = result.scalar_one_or_none()
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="EPS detail not found",
        )
    return RtiEpsDetailRead.model_validate(detail)


@router.get("/submissions/{submission_id}/attempts", response_model=list[RtiSubmissionAttemptRead])
async def list_rti_submission_attempts(
    submission_id: UUID,
    access: AccessContext = Depends(require_permission("rti:read")),
) -> list[RtiSubmissionAttemptRead]:
    submission = await _submission_for_access(access, submission_id)
    result = await access.db.execute(
        select(RtiSubmissionAttempt)
        .where(
            RtiSubmissionAttempt.tenant_id == submission.tenant_id,
            RtiSubmissionAttempt.submission_id == submission.id,
        )
        .order_by(RtiSubmissionAttempt.attempt_number)
    )
    return [RtiSubmissionAttemptRead.model_validate(item) for item in result.scalars().all()]


@router.get("/submissions/{submission_id}/events", response_model=list[RtiSubmissionEventRead])
async def list_rti_submission_events(
    submission_id: UUID,
    access: AccessContext = Depends(require_permission("rti:read")),
) -> list[RtiSubmissionEventRead]:
    submission = await _submission_for_access(access, submission_id)
    result = await access.db.execute(
        select(RtiSubmissionEvent)
        .where(
            RtiSubmissionEvent.tenant_id == submission.tenant_id,
            RtiSubmissionEvent.submission_id == submission.id,
        )
        .order_by(RtiSubmissionEvent.created_at)
    )
    return [RtiSubmissionEventRead.model_validate(item) for item in result.scalars().all()]


@router.get("/reconciliation", response_model=list[RtiReconciliationItemRead])
async def get_rti_reconciliation(
    access: AccessContext = Depends(require_permission("rti:read")),
    status_filter: str | None = None,
) -> list[RtiReconciliationItemRead]:
    items = await list_reconciliation_items(
        access.db,
        access.tenant_id,
        status_filter=status_filter,
    )
    return [RtiReconciliationItemRead.model_validate(item) for item in items]


@router.post("/reconciliation/{item_id}/resolve", response_model=RtiReconciliationItemRead)
async def resolve_rti_reconciliation(
    item_id: UUID,
    payload: RtiReconciliationResolve,
    access: AccessContext = Depends(require_permission("rti:submit")),
) -> RtiReconciliationItemRead:
    item = await resolve_reconciliation_item(
        access.db,
        access.tenant_id,
        item_id,
        payload,
        resolved_by_user_id=access.user.id,
    )
    await access.db.commit()
    return RtiReconciliationItemRead.model_validate(item)


async def _submission_for_access(
    access: AccessContext,
    submission_id: UUID,
) -> RtiSubmission:
    submission = await access.db.get(RtiSubmission, submission_id)
    if submission is None or (
        submission.tenant_id != access.tenant_id and not access.user.is_superuser
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RTI submission not found",
        )
    return submission


async def _eps_correction_payload(
    access: AccessContext,
    original: RtiSubmission,
    correction: RtiCorrectionDraftCreate,
) -> EpsDraftCreate:
    if original.status not in {
        "accepted",
        "rejected",
        "errored",
        "reconciled",
        "correction_required",
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only completed EPS submissions can be corrected",
        )
    result = await access.db.execute(
        select(RtiEpsDetail).where(
            RtiEpsDetail.tenant_id == original.tenant_id,
            RtiEpsDetail.submission_id == original.id,
        )
    )
    detail = result.scalar_one_or_none()
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Original EPS submission is missing its employer summary detail",
        )
    if correction.eps is not None:
        return correction.eps.model_copy(
            update={
                "environment": original.environment,
                "tax_year": detail.tax_year,
                "tax_month": detail.tax_month,
                "period_start": detail.period_start,
                "period_end": detail.period_end,
                "correction_of_submission_id": original.id,
                "force_replace_draft": correction.force_replace_draft,
            }
        )
    return EpsDraftCreate(
        environment=original.environment,
        tax_year=detail.tax_year,
        tax_month=detail.tax_month,
        period_start=detail.period_start,
        period_end=detail.period_end,
        no_payment_for_period=detail.no_payment_for_period,
        period_of_inactivity_from=detail.period_of_inactivity_from,
        period_of_inactivity_to=detail.period_of_inactivity_to,
        employment_allowance_claim=detail.employment_allowance_claim,
        apprenticeship_levy_due_ytd=detail.apprenticeship_levy_due_ytd,
        cis_deductions_suffered_ytd=detail.cis_deductions_suffered_ytd,
        smp_recovered_ytd=detail.smp_recovered_ytd,
        smp_compensation_ytd=detail.smp_compensation_ytd,
        spp_recovered_ytd=detail.spp_recovered_ytd,
        spp_compensation_ytd=detail.spp_compensation_ytd,
        sap_recovered_ytd=detail.sap_recovered_ytd,
        sap_compensation_ytd=detail.sap_compensation_ytd,
        shpp_recovered_ytd=detail.shpp_recovered_ytd,
        shpp_compensation_ytd=detail.shpp_compensation_ytd,
        spbp_recovered_ytd=detail.spbp_recovered_ytd,
        spbp_compensation_ytd=detail.spbp_compensation_ytd,
        correction_of_submission_id=original.id,
        force_replace_draft=correction.force_replace_draft,
    )
