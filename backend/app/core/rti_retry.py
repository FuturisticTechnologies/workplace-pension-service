"""Milestone 7 RTI retry queue services."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rti_errors import is_retryable_submission
from app.core.rti_fps import _record_submission_event, submit_submission
from app.core.rti_reconciliation import upsert_reconciliation_item
from app.models.rti import RtiRetryJob, RtiSubmission
from app.schemas.rti import RtiRetryProcessRead, RtiRetryRequest


async def queue_retry_for_submission(
    db: AsyncSession,
    submission: RtiSubmission,
    payload: RtiRetryRequest,
    *,
    created_by_user_id: UUID | None,
) -> RtiRetryJob:
    if submission.status in {"accepted", "reconciled"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Accepted or reconciled submissions do not need a retry",
        )
    if submission.status == "correction_required":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Submission requires a correction draft, not a retry",
        )
    if submission.status == "rejected" and not is_retryable_submission(
        submission.status,
        submission.hmrc_response_code,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Rejected submissions require a correction, not a retry",
        )

    next_attempt_at = payload.next_attempt_at or datetime.now(UTC)
    result = await db.execute(
        select(RtiRetryJob).where(
            RtiRetryJob.tenant_id == submission.tenant_id,
            RtiRetryJob.submission_id == submission.id,
            RtiRetryJob.status == "queued",
        )
    )
    job = result.scalar_one_or_none()
    if job is None:
        job = RtiRetryJob(
            tenant_id=submission.tenant_id,
            submission_id=submission.id,
            status="queued",
            reason=payload.reason,
            max_attempts=payload.max_attempts,
            next_attempt_at=next_attempt_at,
            created_by_user_id=created_by_user_id,
        )
        db.add(job)
    else:
        job.reason = payload.reason
        job.max_attempts = payload.max_attempts
        job.next_attempt_at = next_attempt_at
        job.last_error = None

    previous = submission.status
    submission.status = "retry_pending"
    submission.retry_after_at = next_attempt_at
    await db.flush()
    await _record_submission_event(
        db,
        submission,
        "retry_queued",
        from_status=previous,
        to_status="retry_pending",
        payload={
            "reason": payload.reason,
            "max_attempts": payload.max_attempts,
            "next_attempt_at": next_attempt_at.isoformat(),
        },
        created_by_user_id=created_by_user_id,
    )
    await db.refresh(job)
    return job


async def list_retry_jobs(
    db: AsyncSession,
    tenant_id: UUID,
    *,
    status_filter: str | None = None,
) -> list[RtiRetryJob]:
    query = (
        select(RtiRetryJob)
        .where(RtiRetryJob.tenant_id == tenant_id)
        .order_by(RtiRetryJob.next_attempt_at, RtiRetryJob.created_at)
    )
    if status_filter:
        query = query.where(RtiRetryJob.status == status_filter)
    result = await db.execute(query)
    return list(result.scalars().all())


async def process_retry_jobs(
    db: AsyncSession,
    tenant_id: UUID,
    *,
    dry_run: bool,
    limit: int,
    created_by_user_id: UUID | None,
) -> RtiRetryProcessRead:
    now = datetime.now(UTC)
    result = await db.execute(
        select(RtiRetryJob)
        .where(
            RtiRetryJob.tenant_id == tenant_id,
            RtiRetryJob.status == "queued",
            RtiRetryJob.next_attempt_at <= now,
        )
        .order_by(RtiRetryJob.next_attempt_at, RtiRetryJob.created_at)
        .limit(limit)
    )
    jobs = list(result.scalars().all())
    processed = 0
    accepted = 0
    failed = 0
    for job in jobs:
        processed += 1
        submission = await db.get(RtiSubmission, job.submission_id)
        if submission is None or submission.tenant_id != tenant_id:
            job.status = "failed"
            job.last_error = "Submission is missing"
            failed += 1
            continue

        job.status = "in_progress"
        job.locked_at = now
        job.attempts_count += 1
        previous = submission.status
        if submission.status in {"retry_pending", "errored", "submitted"}:
            submission.status = "validated"
        await db.flush()
        await _record_submission_event(
            db,
            submission,
            "retry_started",
            from_status=previous,
            to_status=submission.status,
            payload={"retry_job_id": str(job.id), "attempts_count": job.attempts_count},
            created_by_user_id=created_by_user_id,
        )

        try:
            updated = await submit_submission(
                db,
                submission,
                dry_run=dry_run,
                created_by_user_id=created_by_user_id,
            )
        except HTTPException as exc:
            job.last_error = str(exc.detail)
            if exc.status_code < 500 or job.attempts_count >= job.max_attempts:
                job.status = "failed"
                submission.status = "errored"
                failed += 1
            else:
                job.status = "queued"
                job.next_attempt_at = datetime.now(UTC) + _backoff(job.attempts_count)
                submission.status = "retry_pending"
                submission.retry_after_at = job.next_attempt_at
            continue
        except Exception as exc:
            job.last_error = str(exc)
            if job.attempts_count >= job.max_attempts:
                job.status = "failed"
                submission.status = "errored"
                failed += 1
            else:
                job.status = "queued"
                job.next_attempt_at = datetime.now(UTC) + _backoff(job.attempts_count)
                submission.status = "retry_pending"
                submission.retry_after_at = job.next_attempt_at
            continue

        if updated.status in {"accepted", "reconciled"}:
            job.status = "completed"
            job.last_error = None
            accepted += 1
            await upsert_reconciliation_item(
                db,
                updated,
                created_by_user_id=created_by_user_id,
            )
        elif updated.status == "rejected":
            job.status = "completed"
            failed += 1
            await upsert_reconciliation_item(
                db,
                updated,
                created_by_user_id=created_by_user_id,
            )
        else:
            job.last_error = updated.hmrc_response_message
            if job.attempts_count >= job.max_attempts:
                job.status = "failed"
                failed += 1
            else:
                job.status = "queued"
                job.next_attempt_at = datetime.now(UTC) + _backoff(job.attempts_count)
                updated.status = "retry_pending"
                updated.retry_after_at = job.next_attempt_at

    queued_remaining = await _queued_count(db, tenant_id)
    return RtiRetryProcessRead(
        processed=processed,
        accepted=accepted,
        failed=failed,
        queued_remaining=queued_remaining,
    )


async def _queued_count(db: AsyncSession, tenant_id: UUID) -> int:
    result = await db.execute(
        select(func.count(RtiRetryJob.id)).where(
            RtiRetryJob.tenant_id == tenant_id,
            RtiRetryJob.status == "queued",
        )
    )
    return int(result.scalar_one() or 0)


def _backoff(attempts_count: int) -> timedelta:
    return timedelta(minutes=min(60, 5 * max(1, attempts_count)))
