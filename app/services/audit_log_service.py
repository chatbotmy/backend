"""Pencarian log audit untuk administrator dan auditor."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import InvalidInputError
from app.models import AuditLog, AuditStatus, User
from app.services.audit_service import AuditAction

SortField = Literal["timestamp", "user", "action", "status"]
SortOrder = Literal["asc", "desc"]


@dataclass(frozen=True)
class AuditFilter:
    search: str = ""
    user_id: uuid.UUID | None = None
    action: AuditAction | None = None
    status: AuditStatus | None = None
    start: datetime | None = None
    end: datetime | None = None
    sort: SortField = "timestamp"
    order: SortOrder = "desc"

    def __post_init__(self) -> None:
        object.__setattr__(self, "start", _as_utc(self.start))
        object.__setattr__(self, "end", _as_utc(self.end))
        if self.start and self.end and self.start > self.end:
            raise InvalidInputError("Waktu awal harus sebelum waktu akhir.", "from")

    def conditions(self, *, with_status: bool = True) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = []
        if self.search:
            columns = (
                User.full_name,
                AuditLog.username_snapshot,
                AuditLog.action,
                AuditLog.ip_address,
                AuditLog.detail,
            )
            conditions.append(
                or_(*(column.icontains(self.search, autoescape=True) for column in columns))
            )
        if self.user_id is not None:
            conditions.append(AuditLog.user_id == self.user_id)
        if self.action is not None:
            conditions.append(AuditLog.action == self.action)
        if self.start is not None:
            conditions.append(AuditLog.created_at >= self.start)
        if self.end is not None:
            conditions.append(AuditLog.created_at <= self.end)
        if with_status and self.status is not None:
            conditions.append(AuditLog.status == self.status)
        return conditions


def _as_utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _ordering(audit_filter: AuditFilter) -> list[ColumnElement]:
    column = {
        "timestamp": AuditLog.created_at,
        "user": func.lower(func.coalesce(User.full_name, AuditLog.username_snapshot)),
        "action": AuditLog.action,
        "status": AuditLog.status,
    }[audit_filter.sort]
    if audit_filter.order == "asc":
        return [column.asc().nulls_last(), AuditLog.log_id.asc()]
    return [column.desc().nulls_last(), AuditLog.log_id.desc()]


def _joined(statement: Select) -> Select:
    return statement.select_from(AuditLog).outerjoin(User, User.user_id == AuditLog.user_id)


def search_query(audit_filter: AuditFilter) -> Select[tuple[AuditLog, str | None]]:
    return (
        select(AuditLog, User.full_name)
        .outerjoin(User, User.user_id == AuditLog.user_id)
        .where(*audit_filter.conditions())
        .order_by(*_ordering(audit_filter))
    )


def count(db: Session, audit_filter: AuditFilter) -> int:
    return db.scalar(_joined(select(func.count())).where(*audit_filter.conditions()))


def list_logs(
    db: Session, audit_filter: AuditFilter, *, limit: int, offset: int
) -> tuple[Sequence[tuple[AuditLog, str | None]], int]:
    rows = db.execute(search_query(audit_filter).limit(limit).offset(offset)).all()
    return rows, count(db, audit_filter)


def count_by_status(db: Session, audit_filter: AuditFilter) -> dict[AuditStatus, int]:
    """Jumlah per status. Filter status diabaikan agar kartu ringkasan tetap lengkap."""
    rows = db.execute(
        _joined(select(AuditLog.status, func.count()))
        .where(*audit_filter.conditions(with_status=False))
        .group_by(AuditLog.status)
    )
    counts = dict.fromkeys(AuditStatus, 0)
    counts.update({status: total for status, total in rows})
    return counts
