"""Baris audit buatan dengan waktu tetap untuk test log audit."""

from datetime import UTC, datetime

from sqlalchemy import select

from app.models import AuditLog, User

OLD = {"to": "2021-01-01T00:00:00Z"}


def at(day: int, hour: int = 9) -> datetime:
    return datetime(2020, 1, day, hour, tzinfo=UTC)


def add(db, action, status, when, *, username=None, detail=None, ip=None, documents=None):
    user = db.scalar(select(User).where(User.username == username)) if username else None
    log = AuditLog(
        user_id=user.user_id if user else None,
        username_snapshot=username,
        action=action,
        detail=detail,
        documents=documents,
        ip_address=ip,
        status=status,
        created_at=when,
    )
    db.add(log)
    db.flush()
    return log
