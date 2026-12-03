"""Bentuk response log audit dan metrik, mengikuti store audit di frontend."""

import uuid
from datetime import datetime
from typing import Literal

from app.models import AuditLog, AuditStatus
from app.schemas.auth import CamelModel

StatusLabel = Literal["Berhasil", "Gagal", "Warning"]

STATUS_LABELS: dict[AuditStatus, StatusLabel] = {
    AuditStatus.BERHASIL: "Berhasil",
    AuditStatus.GAGAL: "Gagal",
    AuditStatus.WARNING: "Warning",
}
LABEL_STATUSES = {label: status for status, label in STATUS_LABELS.items()}


class AuditLogItem(CamelModel):
    log_id: int
    timestamp: datetime
    user_id: uuid.UUID | None
    name: str | None
    username: str | None
    action: str
    detail: str | None
    documents: list[str]
    ip_address: str | None
    status: StatusLabel

    @classmethod
    def from_row(cls, log: AuditLog, name: str | None) -> "AuditLogItem":
        return cls(
            log_id=log.log_id,
            timestamp=log.created_at,
            user_id=log.user_id,
            name=name,
            username=log.username_snapshot,
            action=log.action,
            detail=log.detail,
            documents=log.documents or [],
            ip_address=log.ip_address,
            status=STATUS_LABELS[log.status],
        )


class AuditCounts(CamelModel):
    all: int
    berhasil: int
    gagal: int
    warning: int


class AuditLogListResponse(CamelModel):
    items: list[AuditLogItem]
    total: int
    counts: AuditCounts
