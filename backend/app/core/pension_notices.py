"""Statutory workplace-pension worker notices: templates, deadlines and issuing."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.pension import PensionNotice, PensionPostponement

NOTICE_DEADLINE_DAYS = 42  # six weeks

# Notice type per assessed worker category / status.
_TEMPLATES: dict[str, tuple[str, str]] = {
    "enrolment": (
        "You have been automatically enrolled in a workplace pension",
        "You are an eligible jobholder and have been enrolled in your employer's pension scheme. "
        "You may opt out within one month of enrolment.",
    ),
    "postponement": (
        "Your pension assessment has been postponed",
        "Your employer has postponed automatic enrolment until the date shown. "
        "You can ask to join the scheme at any time.",
    ),
    "non_eligible": (
        "Your right to join a workplace pension",
        "You are not automatically enrolled but you have the right to ask to join the scheme "
        "and receive an employer contribution.",
    ),
    "entitled": (
        "Your right to join a workplace pension",
        "You are not automatically enrolled but you have the right to ask to join the scheme. "
        "An employer contribution is not required for your earnings level.",
    ),
    "re_enrolment": (
        "You have been re-enrolled in a workplace pension",
        "Your employer has re-enrolled you in the scheme under the three-yearly duty. "
        "You may opt out within one month of re-enrolment.",
    ),
}


def notice_type_for(assessment_status: str, worker_category: str) -> str | None:
    """Return the notice type for an assessment outcome; None when no notice is due."""
    if assessment_status == "eligible":
        return "enrolment"
    if assessment_status == "postponed":
        return "postponement"
    if worker_category == "non_eligible_jobholder":
        return "non_eligible"
    if worker_category == "entitled_worker":
        return "entitled"
    return None


def build_notice(
    *,
    tenant_id: UUID,
    employee_id: UUID,
    notice_type: str,
    worker_category: str,
    trigger_date: date,
) -> PensionNotice:
    subject, body = _TEMPLATES[notice_type]
    return PensionNotice(
        tenant_id=tenant_id,
        employee_id=employee_id,
        notice_type=notice_type,
        worker_category=worker_category,
        trigger_date=trigger_date,
        due_date=trigger_date + timedelta(days=NOTICE_DEADLINE_DAYS),
        status="pending",
        subject=subject,
        body=body,
    )


async def issue_notice(db: AsyncSession, notice: PensionNotice, actor_user_id: UUID | None) -> PensionNotice:
    """Mark a notice issued, stamp notice_sent_at on a postponement, and audit it."""
    if notice.status == "issued":
        return notice
    now = datetime.now(UTC)
    notice.status = "issued"
    notice.issued_at = now
    if notice.notice_type == "postponement":
        from sqlalchemy import select

        result = await db.execute(
            select(PensionPostponement).where(
                PensionPostponement.tenant_id == notice.tenant_id,
                PensionPostponement.employee_id == notice.employee_id,
                PensionPostponement.start_date == notice.trigger_date,
            )
        )
        for postponement in result.scalars().all():
            postponement.notice_sent_at = now
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            event_type="pension.notice_issued",
            entity_type="pension_notice",
            entity_id=str(notice.id),
            payload={
                "employee_id": str(notice.employee_id),
                "notice_type": notice.notice_type,
                "due_date": notice.due_date.isoformat(),
                "late": now.date() > notice.due_date,
            },
        )
    )
    return notice
