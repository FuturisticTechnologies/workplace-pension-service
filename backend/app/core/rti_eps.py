"""Milestone 7 HMRC RTI Employer Payment Summary workflow."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4
from xml.etree import ElementTree as ET

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.hmrc import redact_xml
from app.core.rti_encryption import encrypt_rti_xml_payload
from app.core.rti_fps import (
    IRMARK_SENTINEL,
    TERMINAL_STATUSES,
    _amount,
    _bool,
    _record_audit_log,
    _record_submission_event,
    _split_paye_reference,
)
from app.core.statutory_payments import eps_recoveries_for_period
from app.models.rti import RtiEpsDetail, RtiSubmission
from app.models.tenant import Tenant
from app.schemas.rti import EpsDraftCreate, EpsReadinessRead, RtiReadinessIssue

EPS_MESSAGE_CLASS = "HMRC-PAYE-RTI-EPS"


@dataclass(frozen=True)
class EpsBuildResult:
    xml_payload: str
    redacted_xml_preview: str
    payload_hash: str
    xml_hash: str
    irmark: str


async def assess_eps_readiness(
    db: AsyncSession,
    tenant_id: UUID,
    payload: EpsDraftCreate,
) -> EpsReadinessRead:
    tenant = await _tenant_for_eps(db, tenant_id)
    issues = _eps_readiness_issues(tenant, payload)
    error_count = sum(1 for issue in issues if issue.severity == "error")
    warning_count = sum(1 for issue in issues if issue.severity == "warning")
    return EpsReadinessRead(
        ready=error_count == 0,
        tenant_id=tenant_id,
        tax_year=payload.tax_year,
        tax_month=payload.tax_month,
        issue_count=error_count,
        warning_count=warning_count,
        issues=issues,
    )


async def create_eps_submission_draft(
    db: AsyncSession,
    tenant_id: UUID,
    payload: EpsDraftCreate,
    *,
    created_by_user_id: UUID | None,
) -> RtiSubmission:
    payload = await _with_automatic_statutory_recoveries(db, tenant_id, payload)
    correction_parent = await _correction_parent(db, tenant_id, payload)
    existing = await _existing_eps_submission(db, tenant_id, payload)
    existing_locked = (
        existing is not None
        and (existing.status in TERMINAL_STATUSES or existing.status == "submitted")
    )
    if existing_locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An EPS submission already exists for this tax period and environment",
        )
    if existing is not None and not payload.force_replace_draft:
        return existing

    readiness = await assess_eps_readiness(db, tenant_id, payload)
    if not readiness.ready:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Employer period is not ready for EPS draft creation",
                "issues": [issue.model_dump(mode="json") for issue in readiness.issues],
            },
        )

    build = await build_eps_submission(db, tenant_id, payload, correction_parent)
    previous_status = existing.status if existing is not None else None
    event_type = "draft_replaced" if existing is not None else "draft_created"
    submission = existing or RtiSubmission(
        tenant_id=tenant_id,
        pay_run_id=None,
        submission_type="EPS",
        environment=payload.environment,
        correlation_id=f"PE-{uuid4().hex[:28].upper()}",
        created_by_user_id=created_by_user_id,
    )
    submission.status = "validated"
    submission.tax_year = payload.tax_year
    submission.period_number = payload.tax_month
    submission.tax_month = payload.tax_month
    submission.period_start = payload.period_start
    submission.period_end = payload.period_end
    submission.correction_of_submission_id = payload.correction_of_submission_id
    submission.message_class = EPS_MESSAGE_CLASS
    submission.gateway_test = payload.environment != "production"
    submission.final_submission_for_year = False
    submission.late_reporting_reason = None
    submission.payload_hash = build.payload_hash
    submission.xml_hash = build.xml_hash
    submission.irmark = build.irmark
    submission.redacted_xml_preview = build.redacted_xml_preview
    submission.xml_payload = encrypt_rti_xml_payload(build.xml_payload)
    submission.validation_errors = []
    submission.hmrc_response_code = None
    submission.hmrc_response_message = None
    submission.hmrc_correlation_id = None
    submission.conversation_id = None
    submission.submitted_at = None
    submission.accepted_at = None
    submission.rejected_at = None
    submission.retry_after_at = None
    submission.reconciled_at = None
    if existing is None:
        db.add(submission)
    await db.flush()
    await _upsert_eps_detail(db, tenant_id, submission, payload)
    await _record_submission_event(
        db,
        submission,
        event_type,
        from_status=previous_status,
        to_status=submission.status,
        payload={
            "tax_year": payload.tax_year,
            "tax_month": payload.tax_month,
            "environment": payload.environment,
            "correction_of_submission_id": (
                str(payload.correction_of_submission_id)
                if payload.correction_of_submission_id
                else None
            ),
            "xml_hash": build.xml_hash,
            "payload_hash": build.payload_hash,
        },
        created_by_user_id=created_by_user_id,
    )
    await _record_audit_log(
        db,
        tenant_id,
        event_type=f"rti.eps.{event_type}",
        entity_id=submission.id,
        actor_user_id=created_by_user_id,
        payload={
            "tax_year": payload.tax_year,
            "tax_month": payload.tax_month,
            "environment": payload.environment,
            "xml_hash": build.xml_hash,
        },
    )
    await db.refresh(submission)
    return submission


async def validate_eps_submission(
    db: AsyncSession,
    submission: RtiSubmission,
    *,
    created_by_user_id: UUID | None,
) -> RtiSubmission:
    detail = await _eps_detail_for_submission(db, submission)
    payload = _payload_from_detail(submission, detail)
    readiness = await assess_eps_readiness(db, submission.tenant_id, payload)
    previous = submission.status
    submission.validation_errors = [
        issue.model_dump(mode="json") for issue in readiness.issues if issue.severity == "error"
    ]
    submission.status = "validated" if readiness.ready else "draft"
    await db.flush()
    await _record_submission_event(
        db,
        submission,
        "validated",
        from_status=previous,
        to_status=submission.status,
        payload={
            "ready": readiness.ready,
            "issue_count": readiness.issue_count,
            "warning_count": readiness.warning_count,
        },
        created_by_user_id=created_by_user_id,
    )
    await db.refresh(submission)
    return submission


async def build_eps_submission(
    db: AsyncSession,
    tenant_id: UUID,
    options: EpsDraftCreate,
    correction_parent: RtiSubmission | None = None,
) -> EpsBuildResult:
    tenant = await _tenant_for_eps(db, tenant_id)
    payload_summary = {
        "tenant_id": str(tenant_id),
        "tax_year": options.tax_year,
        "tax_month": options.tax_month,
        "period_start": options.period_start.isoformat(),
        "period_end": options.period_end.isoformat(),
        "no_payment_for_period": options.no_payment_for_period,
        "period_of_inactivity_from": options.period_of_inactivity_from,
        "period_of_inactivity_to": options.period_of_inactivity_to,
        "employment_allowance_claim": options.employment_allowance_claim,
        "apprenticeship_levy_due_ytd": str(options.apprenticeship_levy_due_ytd),
        "cis_deductions_suffered_ytd": str(options.cis_deductions_suffered_ytd),
        "statutory_recoveries": _statutory_summary(options),
        "correction_of_submission_id": (
            str(options.correction_of_submission_id)
            if options.correction_of_submission_id
            else None
        ),
    }

    root = ET.Element("GovTalkMessage")
    ET.SubElement(root, "EnvelopeVersion").text = "2.0"
    header = ET.SubElement(root, "Header")
    message_details = ET.SubElement(header, "MessageDetails")
    ET.SubElement(message_details, "Class").text = EPS_MESSAGE_CLASS
    ET.SubElement(message_details, "Qualifier").text = "request"
    ET.SubElement(message_details, "Function").text = "submit"
    ET.SubElement(message_details, "CorrelationID").text = f"PE-{uuid4().hex[:28].upper()}"
    ET.SubElement(message_details, "GatewayTest").text = (
        "1" if options.environment != "production" else "0"
    )

    ET.SubElement(header, "SenderDetails")
    govtalk_details = ET.SubElement(root, "GovTalkDetails")
    keys = ET.SubElement(govtalk_details, "Keys")
    office, reference = _split_paye_reference(tenant.paye_reference or "")
    ET.SubElement(keys, "Key", Type="TaxOfficeNumber").text = office
    ET.SubElement(keys, "Key", Type="TaxOfficeReference").text = reference

    body = ET.SubElement(root, "Body")
    envelope = ET.SubElement(body, "IRenvelope")
    ET.SubElement(envelope, "IRmark").text = IRMARK_SENTINEL
    eps = ET.SubElement(envelope, "EmployerPaymentSummary")
    employer = ET.SubElement(eps, "Employer")
    ET.SubElement(employer, "PAYEReference").text = tenant.paye_reference
    ET.SubElement(employer, "AccountsOfficeReference").text = tenant.accounts_office_reference
    ET.SubElement(employer, "Name").text = tenant.legal_name
    ET.SubElement(employer, "TaxYear").text = str(options.tax_year)
    ET.SubElement(employer, "TaxMonth").text = str(options.tax_month)
    ET.SubElement(employer, "PeriodStart").text = options.period_start.isoformat()
    ET.SubElement(employer, "PeriodEnd").text = options.period_end.isoformat()
    ET.SubElement(employer, "NoPaymentForPeriod").text = _bool(options.no_payment_for_period)
    ET.SubElement(employer, "EmploymentAllowanceClaim").text = _bool(
        options.employment_allowance_claim
    )
    if options.period_of_inactivity_from and options.period_of_inactivity_to:
        inactivity = ET.SubElement(employer, "PeriodOfInactivity")
        ET.SubElement(inactivity, "From").text = options.period_of_inactivity_from.isoformat()
        ET.SubElement(inactivity, "To").text = options.period_of_inactivity_to.isoformat()
    if correction_parent is not None:
        correction = ET.SubElement(employer, "CorrectionOf")
        ET.SubElement(correction, "CorrelationID").text = correction_parent.correlation_id
        ET.SubElement(correction, "OriginalXmlHash").text = correction_parent.xml_hash

    values = ET.SubElement(eps, "YearToDateValues")
    ET.SubElement(values, "ApprenticeshipLevyDue").text = _amount(
        options.apprenticeship_levy_due_ytd
    )
    ET.SubElement(values, "CISDeductionsSuffered").text = _amount(
        options.cis_deductions_suffered_ytd
    )
    recoveries = ET.SubElement(values, "StatutoryPaymentRecoveries")
    for code, recovered, compensation in _statutory_recoveries(options):
        item = ET.SubElement(recoveries, code)
        ET.SubElement(item, "Recovered").text = _amount(recovered)
        ET.SubElement(item, "Compensation").text = _amount(compensation)

    xml_without_irmark = ET.tostring(root, encoding="unicode")
    body_xml = ET.tostring(body, encoding="unicode")
    irmark = sha256(body_xml.encode("utf-8")).hexdigest()
    xml_payload = xml_without_irmark.replace(IRMARK_SENTINEL, irmark)
    xml_hash = sha256(xml_payload.encode("utf-8")).hexdigest()
    payload_hash = _hash_json(payload_summary)
    return EpsBuildResult(
        xml_payload=xml_payload,
        redacted_xml_preview=redact_xml(xml_payload),
        payload_hash=payload_hash,
        xml_hash=xml_hash,
        irmark=irmark,
    )


async def _with_automatic_statutory_recoveries(
    db: AsyncSession,
    tenant_id: UUID,
    payload: EpsDraftCreate,
) -> EpsDraftCreate:
    if not payload.auto_calculate_statutory_recoveries:
        return payload
    manual_values = [
        payload.smp_recovered_ytd,
        payload.smp_compensation_ytd,
        payload.spp_recovered_ytd,
        payload.spp_compensation_ytd,
    ]
    if any(value > Decimal("0.00") for value in manual_values):
        return payload
    values = await eps_recoveries_for_period(
        db, tenant_id, payload.tax_year, payload.period_end
    )
    return payload.model_copy(update=values)


async def _tenant_for_eps(db: AsyncSession, tenant_id: UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found",
        )
    return tenant


def _eps_readiness_issues(
    tenant: Tenant,
    payload: EpsDraftCreate,
) -> list[RtiReadinessIssue]:
    issues: list[RtiReadinessIssue] = []
    if not tenant.paye_reference:
        issues.append(_issue("error", "TENANT_PAYE_MISSING", "Tenant PAYE reference is required."))
    if not tenant.accounts_office_reference:
        issues.append(
            _issue(
                "error",
                "TENANT_AOREF_MISSING",
                "Tenant accounts office reference is required.",
            )
        )
    expected_start, expected_end = _tax_month_dates(payload.tax_year, payload.tax_month)
    if payload.period_start != expected_start or payload.period_end != expected_end:
        issues.append(
            _issue(
                "error",
                "EPS_PERIOD_DATES_MISMATCH",
                (
                    "EPS period dates must match tax month "
                    f"{payload.tax_month}: {expected_start.isoformat()} to "
                    f"{expected_end.isoformat()}."
                ),
            )
        )
    if payload.no_payment_for_period and _eps_has_positive_values(payload):
        issues.append(
            _issue(
                "warning",
                "EPS_NO_PAYMENT_WITH_VALUES",
                "No-payment EPS has recoveries or liabilities; confirm the period values.",
            )
        )
    if payload.period_of_inactivity_from and not payload.no_payment_for_period:
        issues.append(
            _issue(
                "warning",
                "EPS_INACTIVITY_WITH_PAYMENT",
                "Inactivity is normally reported with a no-payment period.",
            )
        )
    if (
        not payload.no_payment_for_period
        and not payload.employment_allowance_claim
        and not payload.period_of_inactivity_from
        and not _eps_has_positive_values(payload)
    ):
        issues.append(
            _issue(
                "warning",
                "EPS_EMPTY_PERIOD",
                "EPS does not contain recoveries, liabilities, allowance claim or no-payment data.",
            )
        )
    return issues


def _issue(
    severity: str,
    code: str,
    message: str,
) -> RtiReadinessIssue:
    return RtiReadinessIssue(
        severity=severity,
        code=code,
        message=message,
    )


async def _correction_parent(
    db: AsyncSession,
    tenant_id: UUID,
    payload: EpsDraftCreate,
) -> RtiSubmission | None:
    if payload.correction_of_submission_id is None:
        return None
    parent = await db.get(RtiSubmission, payload.correction_of_submission_id)
    if parent is None or parent.tenant_id != tenant_id or parent.submission_type != "EPS":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original EPS submission was not found for this tenant",
        )
    if parent.status not in {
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
    if parent.environment != payload.environment:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="EPS corrections must use the same HMRC environment as the original submission",
        )
    if parent.tax_year != payload.tax_year or parent.tax_month != payload.tax_month:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "EPS corrections must use the same tax year and tax month "
                "as the original submission"
            ),
        )
    return parent


async def _existing_eps_submission(
    db: AsyncSession,
    tenant_id: UUID,
    payload: EpsDraftCreate,
) -> RtiSubmission | None:
    query = select(RtiSubmission).where(
        RtiSubmission.tenant_id == tenant_id,
        RtiSubmission.submission_type == "EPS",
        RtiSubmission.environment == payload.environment,
        RtiSubmission.tax_year == payload.tax_year,
        RtiSubmission.tax_month == payload.tax_month,
    )
    if payload.correction_of_submission_id:
        query = query.where(
            RtiSubmission.correction_of_submission_id == payload.correction_of_submission_id
        )
    else:
        query = query.where(RtiSubmission.correction_of_submission_id.is_(None))
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def _upsert_eps_detail(
    db: AsyncSession,
    tenant_id: UUID,
    submission: RtiSubmission,
    payload: EpsDraftCreate,
) -> None:
    result = await db.execute(
        select(RtiEpsDetail).where(RtiEpsDetail.submission_id == submission.id)
    )
    detail = result.scalar_one_or_none()
    data = {
        "tenant_id": tenant_id,
        "submission_id": submission.id,
        "tax_year": payload.tax_year,
        "tax_month": payload.tax_month,
        "period_start": payload.period_start,
        "period_end": payload.period_end,
        "no_payment_for_period": payload.no_payment_for_period,
        "period_of_inactivity_from": payload.period_of_inactivity_from,
        "period_of_inactivity_to": payload.period_of_inactivity_to,
        "employment_allowance_claim": payload.employment_allowance_claim,
        "apprenticeship_levy_due_ytd": payload.apprenticeship_levy_due_ytd,
        "cis_deductions_suffered_ytd": payload.cis_deductions_suffered_ytd,
        "smp_recovered_ytd": payload.smp_recovered_ytd,
        "smp_compensation_ytd": payload.smp_compensation_ytd,
        "spp_recovered_ytd": payload.spp_recovered_ytd,
        "spp_compensation_ytd": payload.spp_compensation_ytd,
        "sap_recovered_ytd": payload.sap_recovered_ytd,
        "sap_compensation_ytd": payload.sap_compensation_ytd,
        "shpp_recovered_ytd": payload.shpp_recovered_ytd,
        "shpp_compensation_ytd": payload.shpp_compensation_ytd,
        "spbp_recovered_ytd": payload.spbp_recovered_ytd,
        "spbp_compensation_ytd": payload.spbp_compensation_ytd,
    }
    if detail is None:
        db.add(RtiEpsDetail(**data))
        return
    for key, value in data.items():
        setattr(detail, key, value)


async def _eps_detail_for_submission(
    db: AsyncSession,
    submission: RtiSubmission,
) -> RtiEpsDetail:
    result = await db.execute(
        select(RtiEpsDetail).where(
            RtiEpsDetail.tenant_id == submission.tenant_id,
            RtiEpsDetail.submission_id == submission.id,
        )
    )
    detail = result.scalar_one_or_none()
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="EPS submission is missing its employer summary detail",
        )
    return detail


def _payload_from_detail(
    submission: RtiSubmission,
    detail: RtiEpsDetail,
) -> EpsDraftCreate:
    return EpsDraftCreate(
        environment=submission.environment,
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
        correction_of_submission_id=submission.correction_of_submission_id,
        force_replace_draft=True,
    )


def _eps_has_positive_values(payload: EpsDraftCreate) -> bool:
    values = [
        payload.apprenticeship_levy_due_ytd,
        payload.cis_deductions_suffered_ytd,
        payload.smp_recovered_ytd,
        payload.smp_compensation_ytd,
        payload.spp_recovered_ytd,
        payload.spp_compensation_ytd,
        payload.sap_recovered_ytd,
        payload.sap_compensation_ytd,
        payload.shpp_recovered_ytd,
        payload.shpp_compensation_ytd,
        payload.spbp_recovered_ytd,
        payload.spbp_compensation_ytd,
    ]
    return any(value > Decimal("0.00") for value in values)


def _statutory_recoveries(
    payload: EpsDraftCreate,
) -> list[tuple[str, Decimal, Decimal]]:
    return [
        ("SMP", payload.smp_recovered_ytd, payload.smp_compensation_ytd),
        ("SPP", payload.spp_recovered_ytd, payload.spp_compensation_ytd),
        ("SAP", payload.sap_recovered_ytd, payload.sap_compensation_ytd),
        ("ShPP", payload.shpp_recovered_ytd, payload.shpp_compensation_ytd),
        ("SPBP", payload.spbp_recovered_ytd, payload.spbp_compensation_ytd),
    ]


def _statutory_summary(payload: EpsDraftCreate) -> dict[str, dict[str, str]]:
    return {
        code: {
            "recovered": str(recovered),
            "compensation": str(compensation),
        }
        for code, recovered, compensation in _statutory_recoveries(payload)
    }


def _hash_json(value: dict[str, Any]) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return sha256(canonical.encode("utf-8")).hexdigest()


def _tax_month_dates(tax_year: int, tax_month: int) -> tuple[date, date]:
    start_month = tax_month + 3
    start_year = tax_year
    if start_month > 12:
        start_month -= 12
        start_year += 1
    end_month = start_month + 1
    end_year = start_year
    if end_month > 12:
        end_month = 1
        end_year += 1
    return date(start_year, start_month, 6), date(end_year, end_month, 5)
