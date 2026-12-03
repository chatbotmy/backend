"""Tinjau log audit (UC-10, FR-AUDIT-001). Terbuka untuk auditor dan administrator."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.core.dependencies import ClientIp, DbSession, Overseer
from app.models import AuditStatus
from app.schemas.audit import (
    LABEL_STATUSES,
    AuditCounts,
    AuditLogItem,
    AuditLogListResponse,
    StatusLabel,
)
from app.schemas.auth import MessageResponse
from app.schemas.common import SearchText
from app.services import audit_log_service
from app.services.audit_log_service import AuditFilter, SortField, SortOrder
from app.services.audit_service import AuditAction

router = APIRouter(
    prefix="/audit-logs",
    tags=["Audit"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)


def read_filter(
    search: SearchText = "",
    user_id: Annotated[uuid.UUID | None, Query(alias="userId")] = None,
    action: AuditAction | None = None,
    status: StatusLabel | None = None,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
    sort: SortField = "timestamp",
    order: SortOrder = "desc",
) -> AuditFilter:
    return AuditFilter(
        search=search,
        user_id=user_id,
        action=action,
        status=LABEL_STATUSES[status] if status else None,
        start=start,
        end=end,
        sort=sort,
        order=order,
    )


Filter = Annotated[AuditFilter, Depends(read_filter)]


@router.get("", responses={422: {"model": MessageResponse}})
def on_load_audit_logs(
    db: DbSession,
    current: Overseer,
    audit_filter: Filter,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> AuditLogListResponse:
    rows, total = audit_log_service.list_logs(db, audit_filter, limit=limit, offset=offset)
    counts = audit_log_service.count_by_status(db, audit_filter)
    return AuditLogListResponse(
        items=[AuditLogItem.from_row(log, name) for log, name in rows],
        total=total,
        counts=AuditCounts(
            all=sum(counts.values()),
            berhasil=counts[AuditStatus.BERHASIL],
            gagal=counts[AuditStatus.GAGAL],
            warning=counts[AuditStatus.WARNING],
        ),
    )


@router.get(
    "/export",
    response_class=Response,
    responses={
        200: {"content": {"text/csv": {}}, "description": "Berkas CSV log audit"},
        422: {"model": MessageResponse},
    },
)
def on_export_audit_logs(
    db: DbSession, current: Overseer, audit_filter: Filter, ip_address: ClientIp
) -> Response:
    content = audit_log_service.export_csv(db, current, audit_filter, ip_address)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="audit-log-{stamp}.csv"'},
    )
