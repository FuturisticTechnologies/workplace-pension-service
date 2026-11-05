"""Milestone 6 HMRC RTI Full Payment Submission workflow."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4
from xml.etree import ElementTree as ET

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.hmrc import (
    TransactionEngineClient,
    dry_run_transaction_result,
    redact_mapping,
    redact_xml,
)
from app.core.ni import default_ni_reference
from app.core.payroll_framework import PAY_FREQUENCIES
from app.core.rti_encryption import decrypt_rti_xml_payload, encrypt_rti_xml_payload
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.payroll import PayPeriod, PayrollLedgerEntry, PayrollRun, PayrollRunLine
from app.models.rti import (
    EmployeeRtiProfile,
    HmrcConnection,
    RtiSubmission,
    RtiSubmissionAttempt,
    RtiSubmissionEvent,
)
from app.models.statutory_payments import StatutoryPaymentAllocation
from app.models.tenant import Tenant
from app.schemas.rti import (
    FpsDraftCreate,
    RtiCorrectionDraftCreate,
    RtiReadinessIssue,
    RtiReadinessRead,
)

FPS_MESSAGE_CLASS = "HMRC-PAYE-RTI-FPS"
IRMARK_SENTINEL = "__IRMARK_SENTINEL__"
TERMINAL_STATUSES = {"accepted", "rejected", "errored", "reconciled", "correction_required"}
WORKPLACE_NI_CATEGORIES = {"D", "E", "F", "I", "K", "L", "N", "S"}


@dataclass(frozen=True)
class FpsBuildResult:
    xml_payload: str
    redacted_xml_preview: str
    payload_hash: str
    xml_hash: str
    irmark: str
    tax_year: int
    period_number: int


async def assess_fps_readiness(
    db: AsyncSession,
    tenant_id: UUID,
    pay_run_id: UUID,
    *,
    late_reporting_reason: str | None = None,
    today: date | None = None,
) -> RtiReadinessRead:
    context = await _load_fps_context(db, tenant_id, pay_run_id)
    issues = _readiness_issues(context, late_reporting_reason, today or date.today())
    error_count = sum(1 for issue in issues if issue.severity == "error")
    warning_count = sum(1 for issue in issues if issue.severity == "warning")
    return RtiReadinessRead(
        ready=error_count == 0,
        pay_run_id=pay_run_id,
        tenant_id=tenant_id,
        issue_count=error_count,
        warning_count=warning_count,
        employee_count=len(context["lines"]),
        issues=issues,
    )


async def create_fps_submission_draft(
    db: AsyncSession,
    tenant_id: UUID,
    pay_run_id: UUID,
    payload: FpsDraftCreate,
    *,
    created_by_user_id: UUID | None,
) -> RtiSubmission:
    existing = await _existing_submission(db, tenant_id, pay_run_id, payload.environment)
    existing_locked = (
        existing is not None
        and (existing.status in TERMINAL_STATUSES or existing.status == "submitted")
    )
    if existing_locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An RTI submission already exists for this pay run and environment",
        )
    if existing is not None and not payload.force_replace_draft:
        return existing

    readiness = await assess_fps_readiness(
        db,
        tenant_id,
        pay_run_id,
        late_reporting_reason=payload.late_reporting_reason,
    )
    if not readiness.ready:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Pay run is not ready for FPS draft creation",
                "issues": [issue.model_dump(mode="json") for issue in readiness.issues],
            },
        )

    build = await build_fps_submission(db, tenant_id, pay_run_id, payload)
    previous_status = existing.status if existing is not None else None
    event_type = "draft_replaced" if existing is not None else "draft_created"
    submission = existing or RtiSubmission(
        tenant_id=tenant_id,
        pay_run_id=pay_run_id,
        submission_type="FPS",
        environment=payload.environment,
        correlation_id=f"PF-{uuid4().hex[:28].upper()}",
        created_by_user_id=created_by_user_id,
    )
    submission.status = "validated"
    submission.tax_year = build.tax_year
    submission.period_number = build.period_number
    submission.message_class = FPS_MESSAGE_CLASS
    submission.gateway_test = payload.environment != "production"
    submission.final_submission_for_year = payload.final_submission_for_year
    submission.late_reporting_reason = payload.late_reporting_reason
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
    if existing is None:
        db.add(submission)
    await db.flush()
    await _record_submission_event(
        db,
        submission,
        event_type,
        from_status=previous_status,
        to_status=submission.status,
        payload={
            "pay_run_id": str(pay_run_id),
            "environment": payload.environment,
            "xml_hash": build.xml_hash,
            "payload_hash": build.payload_hash,
        },
        created_by_user_id=created_by_user_id,
    )
    await _record_audit_log(
        db,
        tenant_id,
        event_type=f"rti.fps.{event_type}",
        entity_id=submission.id,
        actor_user_id=created_by_user_id,
        payload={
            "pay_run_id": str(pay_run_id),
            "environment": payload.environment,
            "xml_hash": build.xml_hash,
        },
    )
    await db.refresh(submission)
    return submission


async def create_fps_correction_draft(
    db: AsyncSession,
    tenant_id: UUID,
    original_submission: RtiSubmission,
    payload: RtiCorrectionDraftCreate,
    *,
    created_by_user_id: UUID | None,
) -> RtiSubmission:
    if original_submission.tenant_id != tenant_id or original_submission.submission_type != "FPS":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original FPS submission was not found for this tenant",
        )
    if original_submission.pay_run_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Original FPS submission is missing its pay run link",
        )
    if original_submission.status not in TERMINAL_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only completed FPS submissions can be corrected",
        )

    existing = await _existing_correction_submission(db, original_submission)
    existing_locked = (
        existing is not None
        and (existing.status in TERMINAL_STATUSES or existing.status == "submitted")
    )
    if existing_locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A correction submission already exists for this FPS",
        )
    if existing is not None and not payload.force_replace_draft:
        return existing

    options = FpsDraftCreate(
        environment=original_submission.environment,
        final_submission_for_year=original_submission.final_submission_for_year,
        late_reporting_reason=payload.late_reporting_reason,
        force_replace_draft=True,
    )
    pay_run_id = original_submission.pay_run_id
    assert pay_run_id is not None
    readiness = await assess_fps_readiness(
        db,
        tenant_id,
        pay_run_id,
        late_reporting_reason=payload.late_reporting_reason,
    )
    if not readiness.ready:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Pay run is not ready for FPS correction draft creation",
                "issues": [issue.model_dump(mode="json") for issue in readiness.issues],
            },
        )

    build = await build_fps_submission(
        db,
        tenant_id,
        original_submission.pay_run_id,
        options,
    )
    previous_status = existing.status if existing is not None else None
    event_type = "correction_replaced" if existing is not None else "correction_created"
    submission = existing or RtiSubmission(
        tenant_id=tenant_id,
        pay_run_id=original_submission.pay_run_id,
        submission_type="FPS",
        environment=original_submission.environment,
        correlation_id=f"PC-{uuid4().hex[:28].upper()}",
        correction_of_submission_id=original_submission.id,
        created_by_user_id=created_by_user_id,
    )
    submission.status = "validated"
    submission.tax_year = build.tax_year
    submission.period_number = build.period_number
    submission.tax_month = None
    submission.period_start = None
    submission.period_end = None
    submission.message_class = FPS_MESSAGE_CLASS
    submission.gateway_test = original_submission.environment != "production"
    submission.final_submission_for_year = original_submission.final_submission_for_year
    submission.late_reporting_reason = payload.late_reporting_reason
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
    await _record_submission_event(
        db,
        submission,
        event_type,
        from_status=previous_status,
        to_status=submission.status,
        payload={
            "pay_run_id": str(original_submission.pay_run_id),
            "correction_of_submission_id": str(original_submission.id),
            "reason": payload.reason,
            "late_reporting_reason": payload.late_reporting_reason,
            "xml_hash": build.xml_hash,
        },
        created_by_user_id=created_by_user_id,
    )
    await _record_audit_log(
        db,
        tenant_id,
        event_type=f"rti.fps.{event_type}",
        entity_id=submission.id,
        actor_user_id=created_by_user_id,
        payload={
            "pay_run_id": str(original_submission.pay_run_id),
            "correction_of_submission_id": str(original_submission.id),
            "xml_hash": build.xml_hash,
        },
    )
    await db.refresh(submission)
    return submission


async def validate_submission(
    db: AsyncSession,
    submission: RtiSubmission,
    *,
    created_by_user_id: UUID | None,
) -> RtiSubmission:
    pay_run_id = submission.pay_run_id
    assert pay_run_id is not None
    readiness = await assess_fps_readiness(
        db,
        submission.tenant_id,
        pay_run_id,
        late_reporting_reason=submission.late_reporting_reason,
    )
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


async def submit_submission(
    db: AsyncSession,
    submission: RtiSubmission,
    *,
    dry_run: bool,
    created_by_user_id: UUID | None,
) -> RtiSubmission:
    if submission.status != "validated":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only validated RTI submissions can be submitted",
        )

    settings = get_settings()
    live_submission_disabled = (
        submission.environment == "production"
        and not dry_run
        and not settings.hmrc_live_submissions_enabled
    )
    if live_submission_disabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live HMRC submissions are disabled by configuration",
        )
    if not dry_run:
        await _ensure_hmrc_connection_ready(db, submission)

    endpoint_url = _submission_endpoint(submission.environment)
    attempt = await _create_attempt(db, submission, endpoint_url)
    previous = submission.status
    now = datetime.now(UTC)
    submission.status = "submitted"
    submission.submitted_at = now
    await db.flush()
    await _record_submission_event(
        db,
        submission,
        "submitted",
        from_status=previous,
        to_status="submitted",
        payload={"dry_run": dry_run, "endpoint_url": endpoint_url},
        created_by_user_id=created_by_user_id,
    )

    try:
        xml_payload = decrypt_rti_xml_payload(submission.xml_payload)
        result = (
            dry_run_transaction_result(submission.xml_hash)
            if dry_run
            else await TransactionEngineClient().submit(xml_payload, endpoint_url)
        )
    except Exception as exc:
        completed_at = datetime.now(UTC)
        attempt.completed_at = completed_at
        attempt.error_type = type(exc).__name__
        attempt.response_message = str(exc)
        submission.status = "errored"
        submission.rejected_at = completed_at
        submission.hmrc_response_code = "TRANSMISSION_ERROR"
        submission.hmrc_response_message = str(exc)
        await db.flush()
        await _record_submission_event(
            db,
            submission,
            "errored",
            from_status="submitted",
            to_status="errored",
            payload={"error_type": type(exc).__name__},
            created_by_user_id=created_by_user_id,
        )
        await _record_audit_log(
            db,
            submission.tenant_id,
            event_type=f"rti.{submission.submission_type.lower()}.errored",
            entity_id=submission.id,
            actor_user_id=created_by_user_id,
            payload={
                "pay_run_id": str(submission.pay_run_id) if submission.pay_run_id else None,
                "environment": submission.environment,
                "dry_run": dry_run,
                "error_type": type(exc).__name__,
            },
        )
        await db.refresh(submission)
        return submission

    completed_at = datetime.now(UTC)
    attempt.completed_at = completed_at
    attempt.http_status = result.http_status
    attempt.response_code = result.response_code
    attempt.response_message = result.response_message
    attempt.redacted_response_body = redact_xml(result.response_body)
    submission.conversation_id = result.conversation_id
    submission.hmrc_correlation_id = result.correlation_id
    submission.hmrc_response_code = result.response_code
    submission.hmrc_response_message = result.response_message

    accepted = _is_accepted(result)
    previous = submission.status
    if accepted:
        submission.status = "accepted"
        submission.accepted_at = completed_at
    else:
        submission.status = "rejected"
        submission.rejected_at = completed_at
    await db.flush()
    await _record_submission_event(
        db,
        submission,
        "accepted" if accepted else "rejected",
        from_status=previous,
        to_status=submission.status,
        payload={
            "http_status": result.http_status,
            "response_code": result.response_code,
            "hmrc_correlation_id": result.correlation_id,
        },
        created_by_user_id=created_by_user_id,
    )
    await _record_audit_log(
        db,
        submission.tenant_id,
        event_type=f"rti.{submission.submission_type.lower()}.{submission.status}",
        entity_id=submission.id,
        actor_user_id=created_by_user_id,
        payload={
            "pay_run_id": str(submission.pay_run_id) if submission.pay_run_id else None,
            "environment": submission.environment,
            "dry_run": dry_run,
            "response_code": result.response_code,
        },
    )
    await db.refresh(submission)
    return submission


async def build_fps_submission(
    db: AsyncSession,
    tenant_id: UUID,
    pay_run_id: UUID,
    options: FpsDraftCreate,
) -> FpsBuildResult:
    context = await _load_fps_context(db, tenant_id, pay_run_id)
    tenant: Tenant = context["tenant"]
    pay_run: PayrollRun = context["pay_run"]
    period: PayPeriod = context["period"]
    lines: list[PayrollRunLine] = context["lines"]
    employees: dict[UUID, Employee] = context["employees"]
    profiles: dict[UUID, EmployeeRtiProfile] = context["profiles"]
    ledger_entries: list[PayrollLedgerEntry] = context["ledger_entries"]
    allocation_result = await db.execute(
        select(StatutoryPaymentAllocation).where(
            StatutoryPaymentAllocation.tenant_id == tenant_id,
            StatutoryPaymentAllocation.pay_run_id == pay_run_id,
            StatutoryPaymentAllocation.status == "allocated",
        )
    )
    statutory_allocations: dict[UUID, list[StatutoryPaymentAllocation]] = {}
    for allocation in allocation_result.scalars().all():
        statutory_allocations.setdefault(allocation.employee_id, []).append(allocation)

    payload_summary = {
        "tenant_id": str(tenant_id),
        "pay_run_id": str(pay_run_id),
        "tax_year": period.tax_year,
        "period_number": period.period_number,
        "pay_frequency": period.pay_frequency,
        "payment_date": period.payment_date.isoformat(),
        "employee_count": len(lines),
        "gross_earnings": str(pay_run.gross_earnings),
        "total_paye_tax": str(pay_run.total_paye_tax),
        "total_employee_ni": str(pay_run.total_employee_ni),
        "total_employer_ni": str(pay_run.total_employer_ni),
        "ledger_entry_hash": pay_run.ledger_entry_hash,
        "final_submission_for_year": options.final_submission_for_year,
        "late_reporting_reason": options.late_reporting_reason,
        "lines": [
            {
                "employee_id": str(line.employee_id),
                "employee_number": line.employee_number,
                "gross_pay": str(line.gross_pay),
                "taxable_pay": str(line.taxable_pay),
                "paye_tax": str(line.paye_tax),
                "employee_ni": str(line.employee_ni),
                "employer_ni": str(line.employer_ni),
                "net_pay": str(line.net_pay),
                "statutory_payments": [
                    {
                        "type": allocation.payment_type,
                        "amount": str(allocation.amount),
                        "calculation_hash": allocation.calculation_hash,
                    }
                    for allocation in statutory_allocations.get(line.employee_id, [])
                ],
            }
            for line in lines
        ],
    }

    root = ET.Element("GovTalkMessage")
    ET.SubElement(root, "EnvelopeVersion").text = "2.0"
    header = ET.SubElement(root, "Header")
    message_details = ET.SubElement(header, "MessageDetails")
    ET.SubElement(message_details, "Class").text = FPS_MESSAGE_CLASS
    ET.SubElement(message_details, "Qualifier").text = "request"
    ET.SubElement(message_details, "Function").text = "submit"
    ET.SubElement(message_details, "CorrelationID").text = f"PF-{pay_run.id}"
    ET.SubElement(message_details, "GatewayTest").text = (
        "1" if options.environment != "production" else "0"
    )

    sender_details = ET.SubElement(header, "SenderDetails")
    ET.SubElement(sender_details, "IDAuthentication")
    govtalk_details = ET.SubElement(root, "GovTalkDetails")
    keys = ET.SubElement(govtalk_details, "Keys")
    office, reference = _split_paye_reference(tenant.paye_reference or "")
    ET.SubElement(keys, "Key", Type="TaxOfficeNumber").text = office
    ET.SubElement(keys, "Key", Type="TaxOfficeReference").text = reference

    body = ET.SubElement(root, "Body")
    envelope = ET.SubElement(body, "IRenvelope")
    ET.SubElement(envelope, "IRmark").text = IRMARK_SENTINEL
    fps = ET.SubElement(envelope, "FullPaymentSubmission")
    employer = ET.SubElement(fps, "Employer")
    ET.SubElement(employer, "PAYEReference").text = tenant.paye_reference
    ET.SubElement(employer, "AccountsOfficeReference").text = tenant.accounts_office_reference
    ET.SubElement(employer, "Name").text = tenant.legal_name
    ET.SubElement(employer, "TaxYear").text = str(period.tax_year)
    ET.SubElement(employer, "PayFrequency").text = _hmrc_payment_frequency(period.pay_frequency)
    ET.SubElement(employer, "PeriodNumber").text = str(period.period_number)
    ET.SubElement(employer, "PaymentDate").text = period.payment_date.isoformat()
    ET.SubElement(employer, "FinalSubmissionForYear").text = _bool(
        options.final_submission_for_year
    )
    if options.late_reporting_reason:
        ET.SubElement(employer, "LateReportingReason").text = options.late_reporting_reason
    if ledger_entries:
        ET.SubElement(employer, "PayrollLedgerHash").text = ledger_entries[-1].entry_hash

    employee_payments = ET.SubElement(fps, "EmployeePayments")
    for line in lines:
        employee = employees[line.employee_id]
        profile = profiles[line.employee_id]
        payment = ET.SubElement(employee_payments, "EmployeePayment")
        identity = ET.SubElement(payment, "Employee")
        ET.SubElement(identity, "PayrollID").text = profile.payroll_id
        if profile.payroll_id_changed:
            ET.SubElement(identity, "OldPayrollID").text = profile.old_payroll_id
        ET.SubElement(identity, "NINO").text = employee.national_insurance_number
        ET.SubElement(identity, "Title").text = profile.title
        ET.SubElement(identity, "FirstName").text = employee.first_name
        ET.SubElement(identity, "LastName").text = employee.last_name
        ET.SubElement(identity, "DateOfBirth").text = _iso_date(profile.date_of_birth)
        ET.SubElement(identity, "Gender").text = profile.gender
        address = ET.SubElement(identity, "Address")
        ET.SubElement(address, "Line1").text = profile.address_line_1
        if profile.address_line_2:
            ET.SubElement(address, "Line2").text = profile.address_line_2
        ET.SubElement(address, "PostTown").text = profile.city
        if profile.county:
            ET.SubElement(address, "County").text = profile.county
        if profile.postcode:
            ET.SubElement(address, "Postcode").text = profile.postcode
        ET.SubElement(address, "Country").text = profile.country

        employment = ET.SubElement(payment, "Employment")
        ET.SubElement(employment, "StartDate").text = employee.employment_start_date.isoformat()
        if profile.leaving_date:
            ET.SubElement(employment, "LeavingDate").text = profile.leaving_date.isoformat()
        ET.SubElement(employment, "IrregularPaymentPattern").text = _bool(
            profile.irregular_payment_pattern
        )
        ET.SubElement(employment, "HoursNormallyWorked").text = profile.hours_normally_worked
        ET.SubElement(employment, "StarterDeclaration").text = profile.starter_declaration

        totals = await _employee_ytd_totals(db, tenant_id, period, line.employee_id)
        ni_bands = await _employee_ni_band_totals(db, tenant_id, period, line.employee_id)
        payment_details = ET.SubElement(payment, "Payment")
        ET.SubElement(payment_details, "GrossPay").text = _amount(line.gross_pay)
        ET.SubElement(payment_details, "TaxablePay").text = _amount(line.taxable_pay)
        ET.SubElement(payment_details, "TaxDeductedOrRefunded").text = _amount(line.paye_tax)
        ET.SubElement(payment_details, "EmployeeNIC").text = _amount(line.employee_ni)
        ET.SubElement(payment_details, "EmployerNIC").text = _amount(line.employer_ni)
        ET.SubElement(payment_details, "NetPay").text = _amount(line.net_pay)
        ET.SubElement(payment_details, "TaxablePayYTD").text = _amount(totals["taxable_pay"])
        ET.SubElement(payment_details, "TaxPaidYTD").text = _amount(line.tax_due_to_date)
        ET.SubElement(payment_details, "EmployeeNICYTD").text = _amount(
            line.employee_ni_due_to_date
        )
        ET.SubElement(payment_details, "EmployerNICYTD").text = _amount(
            line.employer_ni_due_to_date
        )
        ET.SubElement(payment_details, "TaxCode").text = line.tax_code
        ET.SubElement(payment_details, "TaxBasis").text = line.tax_basis
        employee_statutory = statutory_allocations.get(line.employee_id, [])
        if employee_statutory:
            statutory = ET.SubElement(payment_details, "StatutoryPayments")
            for allocation in employee_statutory:
                item = ET.SubElement(statutory, allocation.payment_type)
                ET.SubElement(item, "Amount").text = _amount(allocation.amount)
                ET.SubElement(item, "EligibleDays").text = str(allocation.eligible_days)
                ET.SubElement(item, "CalculationHash").text = allocation.calculation_hash
        ni = ET.SubElement(payment_details, "NationalInsurance")
        ET.SubElement(ni, "Category").text = line.ni_category
        if profile.workplace_postcode:
            ET.SubElement(ni, "WorkplacePostcode").text = profile.workplace_postcode
        for band, value in ni_bands.items():
            ET.SubElement(ni, band).text = _amount(value)

    xml_without_irmark = ET.tostring(root, encoding="unicode")
    body_xml = ET.tostring(body, encoding="unicode")
    irmark = sha256(body_xml.encode("utf-8")).hexdigest()
    xml_payload = xml_without_irmark.replace(IRMARK_SENTINEL, irmark)
    xml_hash = sha256(xml_payload.encode("utf-8")).hexdigest()
    payload_hash = _hash_json(payload_summary)
    return FpsBuildResult(
        xml_payload=xml_payload,
        redacted_xml_preview=redact_xml(xml_payload),
        payload_hash=payload_hash,
        xml_hash=xml_hash,
        irmark=irmark,
        tax_year=period.tax_year,
        period_number=period.period_number,
    )


async def _load_fps_context(db: AsyncSession, tenant_id: UUID, pay_run_id: UUID) -> dict[str, Any]:
    tenant = await db.get(Tenant, tenant_id)
    pay_run = await db.get(PayrollRun, pay_run_id)
    if tenant is None or pay_run is None or pay_run.tenant_id != tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payroll run not found for tenant",
        )
    period = await db.get(PayPeriod, pay_run.pay_period_id)
    if period is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Payroll run is missing its pay period",
        )

    lines_result = await db.execute(
        select(PayrollRunLine)
        .where(PayrollRunLine.tenant_id == tenant_id, PayrollRunLine.pay_run_id == pay_run.id)
        .order_by(PayrollRunLine.employee_number)
    )
    lines = list(lines_result.scalars().all())
    employee_ids = [line.employee_id for line in lines]
    employees: dict[UUID, Employee] = {}
    profiles: dict[UUID, EmployeeRtiProfile] = {}
    if employee_ids:
        employees_result = await db.execute(
            select(Employee).where(Employee.tenant_id == tenant_id, Employee.id.in_(employee_ids))
        )
        employees = {employee.id: employee for employee in employees_result.scalars().all()}
        profiles_result = await db.execute(
            select(EmployeeRtiProfile).where(
                EmployeeRtiProfile.tenant_id == tenant_id,
                EmployeeRtiProfile.employee_id.in_(employee_ids),
            )
        )
        profiles = {
            profile.employee_id: profile for profile in profiles_result.scalars().all()
        }

    ledger_result = await db.execute(
        select(PayrollLedgerEntry)
        .where(
            PayrollLedgerEntry.tenant_id == tenant_id,
            PayrollLedgerEntry.pay_run_id == pay_run.id,
        )
        .order_by(PayrollLedgerEntry.sequence_number)
    )
    ledger_entries = list(ledger_result.scalars().all())
    return {
        "tenant": tenant,
        "pay_run": pay_run,
        "period": period,
        "lines": lines,
        "employees": employees,
        "profiles": profiles,
        "ledger_entries": ledger_entries,
    }


def _readiness_issues(
    context: dict[str, Any],
    late_reporting_reason: str | None,
    today: date,
) -> list[RtiReadinessIssue]:
    tenant: Tenant = context["tenant"]
    pay_run: PayrollRun = context["pay_run"]
    period: PayPeriod = context["period"]
    lines: list[PayrollRunLine] = context["lines"]
    employees: dict[UUID, Employee] = context["employees"]
    profiles: dict[UUID, EmployeeRtiProfile] = context["profiles"]
    ledger_entries: list[PayrollLedgerEntry] = context["ledger_entries"]
    issues: list[RtiReadinessIssue] = []

    if not tenant.paye_reference:
        issues.append(
            _issue("error", "TENANT_PAYE_MISSING", "Tenant PAYE reference is required.")
        )
    if not tenant.accounts_office_reference:
        issues.append(
            _issue(
                "error",
                "TENANT_AOREF_MISSING",
                "Tenant accounts office reference is required.",
            )
        )
    if pay_run.status != "calculated":
        issues.append(
            _issue(
                "error",
                "PAY_RUN_STATUS",
                "Only calculated pay runs can be submitted.",
            )
        )
    if not lines:
        issues.append(_issue("error", "PAY_RUN_EMPTY", "Pay run has no employee lines."))
    if not ledger_entries or not pay_run.ledger_entry_hash:
        issues.append(
            _issue("error", "LEDGER_EVIDENCE_MISSING", "Pay run ledger evidence is required.")
        )
    if period.payment_date < today and not late_reporting_reason:
        issues.append(
            _issue(
                "error",
                "LATE_REASON_REQUIRED",
                "A late reporting reason is required when payment date has already passed.",
            )
        )

    for line in lines:
        employee = employees.get(line.employee_id)
        employee_name = line.employee_name
        if employee is None:
            issues.append(
                _issue(
                    "error",
                    "EMPLOYEE_MISSING",
                    "Pay run line references an employee record that no longer exists.",
                    line.employee_id,
                    employee_name,
                )
            )
            continue
        profile = profiles.get(line.employee_id)
        if profile is None:
            issues.append(
                _issue(
                    "error",
                    "RTI_PROFILE_MISSING",
                    "Employee RTI profile is required for FPS submissions.",
                    employee.id,
                    employee_name,
                )
            )
            continue
        for field_name, label in _required_profile_fields():
            if not getattr(profile, field_name):
                issues.append(
                    _issue(
                        "error",
                        f"RTI_{field_name.upper()}_MISSING",
                        f"Employee RTI {label} is required.",
                        employee.id,
                        employee_name,
                    )
                )
        if not employee.national_insurance_number and not profile.postcode:
            issues.append(
                _issue(
                    "error",
                    "RTI_NINO_OR_POSTCODE_MISSING",
                    "Employee needs a National Insurance number or postcode for RTI.",
                    employee.id,
                    employee_name,
                )
            )
        if line.ni_category in WORKPLACE_NI_CATEGORIES and not profile.workplace_postcode:
            issues.append(
                _issue(
                    "error",
                    "RTI_WORKPLACE_POSTCODE_MISSING",
                    "Workplace postcode is required for special NI relief categories.",
                    employee.id,
                    employee_name,
                )
            )
        left_before_period = (
            profile.leaving_date
            and profile.leaving_date < period.period_start
            and not profile.payment_after_leaving
        )
        if left_before_period:
            issues.append(
                _issue(
                    "warning",
                    "RTI_LEFT_EMPLOYEE_PAYMENT",
                    "Employee has a leaving date before the pay period; "
                    "mark payment after leaving if valid.",
                    employee.id,
                    employee_name,
                )
            )
    return issues


def _required_profile_fields() -> list[tuple[str, str]]:
    return [
        ("title", "title"),
        ("date_of_birth", "date of birth"),
        ("gender", "gender"),
        ("address_line_1", "address line 1"),
        ("city", "town or city"),
        ("country", "country"),
        ("payroll_id", "payroll ID"),
        ("hours_normally_worked", "hours normally worked band"),
        ("starter_declaration", "starter declaration"),
    ]


def _issue(
    severity: str,
    code: str,
    message: str,
    employee_id: UUID | None = None,
    employee_name: str | None = None,
) -> RtiReadinessIssue:
    return RtiReadinessIssue(
        severity=severity,
        code=code,
        message=message,
        employee_id=employee_id,
        employee_name=employee_name,
    )


async def _existing_submission(
    db: AsyncSession,
    tenant_id: UUID,
    pay_run_id: UUID,
    environment: str,
) -> RtiSubmission | None:
    result = await db.execute(
        select(RtiSubmission).where(
            RtiSubmission.tenant_id == tenant_id,
            RtiSubmission.pay_run_id == pay_run_id,
            RtiSubmission.submission_type == "FPS",
            RtiSubmission.environment == environment,
            RtiSubmission.correction_of_submission_id.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def _existing_correction_submission(
    db: AsyncSession,
    original_submission: RtiSubmission,
) -> RtiSubmission | None:
    result = await db.execute(
        select(RtiSubmission).where(
            RtiSubmission.tenant_id == original_submission.tenant_id,
            RtiSubmission.submission_type == original_submission.submission_type,
            RtiSubmission.environment == original_submission.environment,
            RtiSubmission.correction_of_submission_id == original_submission.id,
        )
    )
    return result.scalar_one_or_none()


async def _employee_ytd_totals(
    db: AsyncSession,
    tenant_id: UUID,
    period: PayPeriod,
    employee_id: UUID,
) -> dict[str, Decimal]:
    result = await db.execute(
        select(
            func.coalesce(func.sum(PayrollRunLine.taxable_pay), Decimal("0.00")),
            func.coalesce(func.sum(PayrollRunLine.paye_tax), Decimal("0.00")),
            func.coalesce(func.sum(PayrollRunLine.employee_ni), Decimal("0.00")),
            func.coalesce(func.sum(PayrollRunLine.employer_ni), Decimal("0.00")),
        )
        .join(PayrollRun, PayrollRun.id == PayrollRunLine.pay_run_id)
        .join(PayPeriod, PayPeriod.id == PayrollRun.pay_period_id)
        .where(
            PayrollRunLine.tenant_id == tenant_id,
            PayrollRunLine.employee_id == employee_id,
            PayPeriod.tenant_id == tenant_id,
            PayPeriod.tax_year == period.tax_year,
            PayPeriod.pay_frequency == period.pay_frequency,
            PayPeriod.period_number <= period.period_number,
        )
    )
    taxable, paye, employee_ni, employer_ni = result.one()
    return {
        "taxable_pay": Decimal(str(taxable or "0.00")),
        "paye_tax": Decimal(str(paye or "0.00")),
        "employee_ni": Decimal(str(employee_ni or "0.00")),
        "employer_ni": Decimal(str(employer_ni or "0.00")),
    }


async def _employee_ni_band_totals(
    db: AsyncSession,
    tenant_id: UUID,
    period: PayPeriod,
    employee_id: UUID,
) -> dict[str, Decimal]:
    result = await db.execute(
        select(PayrollRunLine)
        .join(PayrollRun, PayrollRun.id == PayrollRunLine.pay_run_id)
        .join(PayPeriod, PayPeriod.id == PayrollRun.pay_period_id)
        .where(
            PayrollRunLine.tenant_id == tenant_id,
            PayrollRunLine.employee_id == employee_id,
            PayPeriod.tenant_id == tenant_id,
            PayPeriod.tax_year == period.tax_year,
            PayPeriod.pay_frequency == period.pay_frequency,
            PayPeriod.period_number <= period.period_number,
        )
    )
    totals = {
        "EarningsAtLELYTD": Decimal("0.00"),
        "EarningsAboveLELToPTYTD": Decimal("0.00"),
        "EarningsAbovePTToUELYTD": Decimal("0.00"),
        "EarningsAboveUELYTD": Decimal("0.00"),
    }
    for line in result.scalars().all():
        bands = _ni_bands_for_line(period.pay_frequency, line)
        for key, value in bands.items():
            totals[key] += value
    return totals


def _ni_bands_for_line(pay_frequency: str, line: PayrollRunLine) -> dict[str, Decimal]:
    reference = default_ni_reference(2026)
    divisor = _frequency_divisor(pay_frequency)
    lel = _money(reference.lower_earnings_limit / divisor)
    pt = line.ni_primary_threshold
    uel = line.ni_upper_earnings_limit
    niable = line.niable_pay
    if "director" in line.ni_calculation_basis:
        lel = reference.lower_earnings_limit
    return {
        "EarningsAtLELYTD": _money(min(niable, lel)),
        "EarningsAboveLELToPTYTD": _money(max(Decimal("0.00"), min(niable, pt) - lel)),
        "EarningsAbovePTToUELYTD": _money(max(Decimal("0.00"), min(niable, uel) - pt)),
        "EarningsAboveUELYTD": _money(max(Decimal("0.00"), niable - uel)),
    }


def _frequency_divisor(pay_frequency: str) -> Decimal:
    for item in PAY_FREQUENCIES:
        if item["code"] == pay_frequency:
            return Decimal(str(item["periods_per_tax_year"]))
    return Decimal("12")


async def _create_attempt(
    db: AsyncSession,
    submission: RtiSubmission,
    endpoint_url: str,
) -> RtiSubmissionAttempt:
    result = await db.execute(
        select(func.coalesce(func.max(RtiSubmissionAttempt.attempt_number), 0)).where(
            RtiSubmissionAttempt.submission_id == submission.id
        )
    )
    attempt_number = int(result.scalar_one() or 0) + 1
    attempt = RtiSubmissionAttempt(
        tenant_id=submission.tenant_id,
        submission_id=submission.id,
        attempt_number=attempt_number,
        endpoint_url=endpoint_url,
        request_xml_hash=submission.xml_hash,
        started_at=datetime.now(UTC),
    )
    db.add(attempt)
    await db.flush()
    return attempt


async def _ensure_hmrc_connection_ready(
    db: AsyncSession,
    submission: RtiSubmission,
) -> None:
    result = await db.execute(
        select(HmrcConnection).where(
            HmrcConnection.tenant_id == submission.tenant_id,
            HmrcConnection.environment == submission.environment,
        )
    )
    connection = result.scalar_one_or_none()
    if (
        connection is None
        or connection.status != "configured"
        or not connection.credential_secret_ref
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Configured HMRC connection and credential secret reference are required",
        )


async def _record_submission_event(
    db: AsyncSession,
    submission: RtiSubmission,
    event_type: str,
    *,
    from_status: str | None,
    to_status: str | None,
    payload: dict[str, Any],
    created_by_user_id: UUID | None,
) -> None:
    db.add(
        RtiSubmissionEvent(
            tenant_id=submission.tenant_id,
            submission_id=submission.id,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            payload=redact_mapping(payload),
            created_by_user_id=created_by_user_id,
            created_at=datetime.now(UTC),
        )
    )


async def _record_audit_log(
    db: AsyncSession,
    tenant_id: UUID,
    *,
    event_type: str,
    entity_id: UUID | str,
    actor_user_id: UUID | None,
    payload: dict[str, Any],
) -> None:
    _ = tenant_id
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            event_type=event_type,
            entity_type="rti_submission",
            entity_id=str(entity_id),
            payload=redact_mapping(payload),
        )
    )


def _submission_endpoint(environment: str) -> str:
    settings = get_settings()
    if environment == "production":
        return settings.hmrc_live_transaction_engine_submission_url
    return settings.hmrc_transaction_engine_submission_url


def _is_accepted(result: Any) -> bool:
    if 200 <= result.http_status < 300 and "ERROR" not in result.response_code.upper():
        return True
    return result.response_code.upper() in {"ACCEPTED", "OK", "DRY_RUN_ACCEPTED"}


def _hmrc_payment_frequency(pay_frequency: str) -> str:
    for item in PAY_FREQUENCIES:
        if item["code"] == pay_frequency:
            return str(item["hmrc_payment_frequency"])
    return pay_frequency


def _split_paye_reference(reference: str) -> tuple[str, str]:
    if "/" in reference:
        office, suffix = reference.split("/", 1)
        return office, suffix
    return reference[:3], reference[3:]


def _amount(value: Decimal) -> str:
    return f"{_money(value):.2f}"


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


def _bool(value: bool) -> str:
    return "yes" if value else "no"


def _iso_date(value: date | None) -> str:
    if value is None:
        return ""
    return value.isoformat()


def _hash_json(value: dict[str, Any]) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return sha256(canonical.encode("utf-8")).hexdigest()
