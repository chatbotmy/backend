"""Pembatas percobaan login, dihitung dari audit log (FR-AUTH-005 pada DPPL)."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, AuditStatus
from app.services.audit_service import AuditAction

WINDOW = timedelta(minutes=15)
MAX_FAILURES_PER_ACCOUNT = 5
MAX_FAILURES_PER_IP = 30


def try_lock(db: Session, username: str, ip_address: str) -> bool:
    """Percobaan paralel untuk akun dan IP yang sama ditolak agar batas tidak terlampaui."""
    key = f"login:{ip_address}:{username.lower()}"
    return db.scalar(select(func.pg_try_advisory_xact_lock(func.hashtextextended(key, 0))))


def _attempts(status: AuditStatus, ip_address: str):
    return (
        AuditLog.action == AuditAction.LOGIN_ATTEMPT,
        AuditLog.status == status,
        AuditLog.ip_address == ip_address,
        AuditLog.created_at > func.now() - WINDOW,
    )


def account_failures(db: Session, username: str, ip_address: str) -> int:
    """Kegagalan sejak login berhasil terakhir dalam jendela waktu."""
    same_account = func.lower(AuditLog.username_snapshot) == func.lower(username)
    last_success = (
        select(func.coalesce(func.max(AuditLog.log_id), 0))
        .where(same_account, *_attempts(AuditStatus.BERHASIL, ip_address))
        .scalar_subquery()
    )
    return db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(
            same_account,
            AuditLog.log_id > last_success,
            *_attempts(AuditStatus.GAGAL, ip_address),
        )
    )


def ip_failures(db: Session, ip_address: str) -> int:
    return db.scalar(
        select(func.count()).select_from(AuditLog).where(*_attempts(AuditStatus.GAGAL, ip_address))
    )


def is_blocked(db: Session, username: str, ip_address: str) -> bool:
    return (
        account_failures(db, username, ip_address) >= MAX_FAILURES_PER_ACCOUNT
        or ip_failures(db, ip_address) >= MAX_FAILURES_PER_IP
    )
