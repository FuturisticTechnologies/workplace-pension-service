"""Milestone 4 PAYE tax-code history endpoints."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.core.database import set_tenant_context
from app.core.idempotency import (
    complete_idempotency_reservation,
    lookup_idempotency_key,
)
from app.core.rbac import AccessContext, require_permission
from app.core.tenancy import resolve_tenant_id
from app.models.employee import Employee
from app.models.paye import TaxCodeHistory
from app.schemas.tax_code import TaxCodeHistoryCreate, TaxCodeHistoryRead

router = APIRouter()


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


@router.get("", response_model=list[TaxCodeHistoryRead])
async def list_tax_code_history(
    access: AccessContext = Depends(require_permission("employees:read")),
    employee_id: UUID | None = None,
    tenant_id: UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[TaxCodeHistoryRead]:
    resolved_tenant_id = await _tenant_for_request(access, tenant_id)
    stmt = (
        select(TaxCodeHistory)
        .where(TaxCodeHistory.tenant_id == resolved_tenant_id)
        .order_by(TaxCodeHistory.effective_from.desc(), TaxCodeHistory.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if employee_id is not None:
        stmt = stmt.where(TaxCodeHistory.employee_id == employee_id)
    result = await access.db.execute(stmt)
    return [
        TaxCodeHistoryRead.model_validate(row)
        for row in result.scalars().all()
    ]


@router.post("", response_model=TaxCodeHistoryRead, status_code=status.HTTP_201_CREATED)
async def create_tax_code_history(
    payload: TaxCodeHistoryCreate,
    request: Request,
    access: AccessContext = Depends(require_permission("employees:write")),
) -> TaxCodeHistoryRead:
    tenant_id = await _tenant_for_request(access, payload.tenant_id)
    cached, reservation = await lookup_idempotency_key(
        access.db,
        request,
        payload,
        tenant_id=tenant_id,
    )
    if cached is not None:
        return TaxCodeHistoryRead.model_validate(cached)

    try:
        history = await _apply_tax_code_change(
            access,
            tenant_id,
            payload,
        )
        response = TaxCodeHistoryRead.model_validate(history)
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
            detail="A tax-code change already exists for this employee and effective date",
        ) from exc
    return response


async def _apply_tax_code_change(
    access: AccessContext,
    tenant_id: UUID,
    payload: TaxCodeHistoryCreate,
) -> TaxCodeHistory:
    employee = await access.db.get(Employee, payload.employee_id)
    if employee is None or employee.tenant_id != tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found",
        )

    same_date = await access.db.execute(
        select(TaxCodeHistory.id).where(
            TaxCodeHistory.tenant_id == tenant_id,
            TaxCodeHistory.employee_id == employee.id,
            TaxCodeHistory.effective_from == payload.effective_from,
        )
    )
    if same_date.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A tax-code change already exists for this effective date",
        )

    overlapping = await access.db.execute(
        select(TaxCodeHistory).where(
            TaxCodeHistory.tenant_id == tenant_id,
            TaxCodeHistory.employee_id == employee.id,
            TaxCodeHistory.effective_from < payload.effective_from,
            or_(
                TaxCodeHistory.effective_to.is_(None),
                TaxCodeHistory.effective_to >= payload.effective_from,
            ),
        )
    )
    previous_ids: list[str] = []
    day_before_new_code = payload.effective_from - timedelta(days=1)
    for existing in overlapping.scalars().all():
        existing.effective_to = day_before_new_code
        existing.status = "superseded"
        previous_ids.append(str(existing.id))

    today = datetime.now(UTC).date()
    history = TaxCodeHistory(
        tenant_id=tenant_id,
        employee_id=employee.id,
        tax_code=payload.tax_code,
        tax_basis=payload.tax_basis or "cumulative",
        status="active" if payload.effective_from <= today else "pending",
        source=payload.source,
        notice_reference=payload.notice_reference,
        effective_from=payload.effective_from,
        context={"previous_tax_code_ids": previous_ids},
        created_by_user_id=access.user.id,
    )
    access.db.add(history)
    await access.db.flush()
    await access.db.refresh(history)

    if payload.effective_from <= today:
        employee.tax_code = history.tax_code
    return history
