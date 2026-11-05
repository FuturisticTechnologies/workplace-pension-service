"""Milestone 7 RTI polling and reconciliation services."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, cast
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.hmrc import TransactionEngineClient, TransactionEngineResult, redact_xml
from app.core.rti_fps import _record_audit_log, _record_submission_event
from app.models.payroll import PayrollRun
from app.models.rti import RtiEpsDetail, RtiReconciliationItem, RtiSubmission
from app.schemas.rti import RtiPollRequest, RtiReconciliationResolve


async def poll_submission_status(
    db: AsyncSession,
    submission: RtiSubmission,
    payload: RtiPollRequest,
    *,
    created_by_user_id: UUID | None,
) -> RtiSubmission:
    if submission.status not in {
        "submitted",
        "accepted",
        "rejected",
        "errored",
        "retry_pending",
        "polling",
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only submitted or completed RTI submissions can be polled",
        )

    previous = submission.status
    now = datetime.now(UTC)
    hmrc_status = payload.hmrc_status
    poll_result: TransactionEngineResult | None = None
    poll_source = "manual_override" if hmrc_status is not None else "hmrc"
    endpoint_url: str | None = None
    if payload.dry_run:
        poll_source = "dry_run"
        if hmrc_status is None:
            hmrc_status = "accepted" if submission.status != "rejected" else "rejected"
    elif hmrc_status is None:
        live_poll_disabled = (
            submission.environment == "production"
            and not get_settings().hmrc_live_submissions_enabled
        )
        if live_poll_disabled:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Live HMRC polling is disabled by configuration",
            )
        if not submission.conversation_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="HMRC conversation id is required before polling a live submission",
            )
        endpoint_url = _poll_endpoint(submission.environment)
        poll_result = await TransactionEngineClient().poll(
            submission.conversation_id,
            endpoint_url,
            correlation_id=submission.correlation_id,
        )
        hmrc_status = cast(
            Literal["accepted", "rejected", "pending"],
            _status_from_poll_result(poll_result),
        )

    if hmrc_status is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="HMRC status could not be determined from the poll response",
        )

    submission.status = {
        "accepted": "accepted",
        "rejected": "rejected",
        "pending": "polling",
    }[hmrc_status]
    submission.hmrc_response_code = (
        poll_result.response_code if poll_result is not None else f"POLL_{hmrc_status.upper()}"
    )
    submission.hmrc_response_message = (
        payload.response_message
        or (poll_result.response_message if poll_result is not None else None)
        or _poll_message(hmrc_status)
    )
    if poll_result is not None:
        submission.hmrc_correlation_id = (
            poll_result.correlation_id or submission.hmrc_correlation_id
        )
        submission.conversation_id = poll_result.conversation_id or submission.conversation_id
    if hmrc_status == "accepted":
        submission.accepted_at = submission.accepted_at or now
        submission.rejected_at = None
    elif hmrc_status == "rejected":
        submission.rejected_at = submission.rejected_at or now

    await db.flush()
    await _record_submission_event(
        db,
        submission,
        "poll_completed",
        from_status=previous,
        to_status=submission.status,
        payload={
            "dry_run": payload.dry_run,
            "poll_source": poll_source,
            "endpoint_url": endpoint_url,
            "hmrc_status": hmrc_status,
            "hmrc_amount": str(payload.hmrc_amount) if payload.hmrc_amount is not None else None,
            "response_code": submission.hmrc_response_code,
            "redacted_response_body": (
                redact_xml(poll_result.response_body) if poll_result is not None else None
            ),
        },
        created_by_user_id=created_by_user_id,
    )
    if hmrc_status in {"accepted", "rejected"}:
        await upsert_reconciliation_item(
            db,
            submission,
            hmrc_amount=payload.hmrc_amount,
            created_by_user_id=created_by_user_id,
        )
    await db.refresh(submission)
    return submission


async def upsert_reconciliation_item(
    db: AsyncSession,
    submission: RtiSubmission,
    *,
    hmrc_amount: Decimal | None = None,
    created_by_user_id: UUID | None,
) -> RtiReconciliationItem:
    expected_amount = await _expected_submission_amount(db, submission)
    reconciled_hmrc_amount = hmrc_amount if hmrc_amount is not None else expected_amount
    difference = reconciled_hmrc_amount - expected_amount
    result = await db.execute(
        select(RtiReconciliationItem).where(
            RtiReconciliationItem.tenant_id == submission.tenant_id,
            RtiReconciliationItem.submission_id == submission.id,
        )
    )
    item = result.scalar_one_or_none()
    description = _reconciliation_description(submission, difference)
    if item is None:
        item = RtiReconciliationItem(
            tenant_id=submission.tenant_id,
            submission_id=submission.id,
            tax_year=submission.tax_year,
            tax_month=submission.tax_month,
            period_number=submission.period_number,
            item_type=submission.submission_type.lower(),
            status="open",
            expected_amount=expected_amount,
            hmrc_amount=reconciled_hmrc_amount,
            difference_amount=difference,
            hmrc_reference=submission.hmrc_correlation_id or submission.correlation_id,
            description=description,
        )
        db.add(item)
    else:
        item.expected_amount = expected_amount
        item.hmrc_amount = reconciled_hmrc_amount
        item.difference_amount = difference
        item.hmrc_reference = submission.hmrc_correlation_id or submission.correlation_id
        item.description = description
        if item.status == "resolved" and difference != Decimal("0.00"):
            item.status = "open"
            item.resolved_at = None
            item.resolved_by_user_id = None
            item.resolution_note = None

    if submission.status == "rejected":
        previous = submission.status
        item.status = "open"
        submission.status = "correction_required"
        await _record_submission_event(
            db,
            submission,
            "correction_required",
            from_status=previous,
            to_status="correction_required",
            payload={"hmrc_reference": item.hmrc_reference},
            created_by_user_id=created_by_user_id,
        )
    elif difference == Decimal("0.00"):
        item.status = "resolved"
        item.resolved_at = item.resolved_at or datetime.now(UTC)
        item.resolution_note = item.resolution_note or "Auto-reconciled after HMRC confirmation."
        submission.status = "reconciled"
        submission.reconciled_at = item.resolved_at
        await _record_submission_event(
            db,
            submission,
            "reconciled",
            from_status="accepted",
            to_status="reconciled",
            payload={
                "expected_amount": str(expected_amount),
                "hmrc_amount": str(reconciled_hmrc_amount),
            },
            created_by_user_id=created_by_user_id,
        )

    await _record_audit_log(
        db,
        submission.tenant_id,
        event_type=f"rti.{submission.submission_type.lower()}.reconciliation_recorded",
        entity_id=submission.id,
        actor_user_id=created_by_user_id,
        payload={
            "expected_amount": str(expected_amount),
            "hmrc_amount": str(reconciled_hmrc_amount),
            "difference_amount": str(difference),
        },
    )
    await db.flush()
    await db.refresh(item)
    return item


async def list_reconciliation_items(
    db: AsyncSession,
    tenant_id: UUID,
    *,
    status_filter: str | None = None,
) -> list[RtiReconciliationItem]:
    query = (
        select(RtiReconciliationItem)
        .where(RtiReconciliationItem.tenant_id == tenant_id)
        .order_by(RtiReconciliationItem.created_at.desc())
    )
    if status_filter:
        query = query.where(RtiReconciliationItem.status == status_filter)
    result = await db.execute(query)
    return list(result.scalars().all())


async def resolve_reconciliation_item(
    db: AsyncSession,
    tenant_id: UUID,
    item_id: UUID,
    payload: RtiReconciliationResolve,
    *,
    resolved_by_user_id: UUID | None,
) -> RtiReconciliationItem:
    item = await db.get(RtiReconciliationItem, item_id)
    if item is None or item.tenant_id != tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RTI reconciliation item not found",
        )
    item.status = "resolved"
    item.resolved_at = datetime.now(UTC)
    item.resolved_by_user_id = resolved_by_user_id
    item.resolution_note = payload.resolution_note
    submission = await db.get(RtiSubmission, item.submission_id)
    if submission is not None:
        previous = submission.status
        submission.status = "reconciled"
        submission.reconciled_at = item.resolved_at
        await _record_submission_event(
            db,
            submission,
            "reconciliation_resolved",
            from_status=previous,
            to_status="reconciled",
            payload={"resolution_note": payload.resolution_note},
            created_by_user_id=resolved_by_user_id,
        )
    await db.flush()
    await db.refresh(item)
    return item


async def _expected_submission_amount(
    db: AsyncSession,
    submission: RtiSubmission,
) -> Decimal:
    if submission.submission_type == "FPS" and submission.pay_run_id is not None:
        pay_run = await db.get(PayrollRun, submission.pay_run_id)
        if pay_run is None:
            return Decimal("0.00")
        return _money(
            Decimal(str(pay_run.total_paye_tax))
            + Decimal(str(pay_run.total_employee_ni))
            + Decimal(str(pay_run.total_employer_ni))
        )
    result = await db.execute(
        select(RtiEpsDetail).where(RtiEpsDetail.submission_id == submission.id)
    )
    eps = result.scalar_one_or_none()
    if eps is None:
        return Decimal("0.00")
    return _money(
        Decimal(str(eps.apprenticeship_levy_due_ytd))
        - Decimal(str(eps.cis_deductions_suffered_ytd))
        - Decimal(str(eps.smp_recovered_ytd))
        - Decimal(str(eps.smp_compensation_ytd))
        - Decimal(str(eps.spp_recovered_ytd))
        - Decimal(str(eps.spp_compensation_ytd))
        - Decimal(str(eps.sap_recovered_ytd))
        - Decimal(str(eps.sap_compensation_ytd))
        - Decimal(str(eps.shpp_recovered_ytd))
        - Decimal(str(eps.shpp_compensation_ytd))
        - Decimal(str(eps.spbp_recovered_ytd))
        - Decimal(str(eps.spbp_compensation_ytd))
    )


def _reconciliation_description(submission: RtiSubmission, difference: Decimal) -> str:
    if difference == Decimal("0.00"):
        return f"{submission.submission_type} submission matches HMRC confirmation."
    return (
        f"{submission.submission_type} submission differs from HMRC confirmation "
        f"by {difference:.2f}."
    )


def _poll_message(hmrc_status: str) -> str:
    if hmrc_status == "accepted":
        return "HMRC poll confirmed accepted submission."
    if hmrc_status == "rejected":
        return "HMRC poll confirmed rejected submission."
    return "HMRC poll indicates submission is still pending."


def _poll_endpoint(environment: str) -> str:
    settings = get_settings()
    if environment == "production":
        return settings.hmrc_live_transaction_engine_poll_url
    return settings.hmrc_transaction_engine_poll_url


def _status_from_poll_result(result: TransactionEngineResult) -> str:
    haystack = " ".join(
        [
            result.response_code,
            result.response_message,
            result.response_body[:2000],
        ]
    ).upper()
    if any(term in haystack for term in ("REJECT", "ERROR", "FAIL", "INVALID")):
        return "rejected"
    if any(term in haystack for term in ("PENDING", "PROCESSING", "QUEUED", "IN_PROGRESS")):
        return "pending"
    if any(term in haystack for term in ("ACCEPT", "SUCCESS", "COMPLETE", "OK")):
        return "accepted"
    if 200 <= result.http_status < 300:
        return "accepted"
    return "pending"


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))
