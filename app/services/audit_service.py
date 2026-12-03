"""Pencatatan audit. Tabel audit_logs hanya menerima penambahan baris."""

from enum import StrEnum

from sqlalchemy.orm import Session

from app.models import AuditLog, AuditStatus, User


class AuditAction(StrEnum):
    LOGIN_ATTEMPT = "LOGIN_ATTEMPT"
    LOGOUT = "LOGOUT"
    ACCESS_DENIED = "ACCESS_DENIED"
    SECURITY_ALERT = "SECURITY_ALERT"
    QUERY = "QUERY"
    CHAT_DELETED = "CHAT_DELETED"
    CLASSIFICATION_CREATED = "CLASSIFICATION_CREATED"
    CLASSIFICATION_DELETED = "CLASSIFICATION_DELETED"
    ROLE_CREATED = "ROLE_CREATED"
    ROLE_UPDATED = "ROLE_UPDATED"
    ROLE_DELETED = "ROLE_DELETED"
    USER_CREATED = "USER_CREATED"
    USER_UPDATED = "USER_UPDATED"
    USER_DELETED = "USER_DELETED"
    DOCUMENT_UPLOADED = "DOCUMENT_UPLOADED"
    DOCUMENT_VIEWED = "DOCUMENT_VIEWED"
    DOCUMENT_UPDATED = "DOCUMENT_UPDATED"
    DOCUMENT_DELETED = "DOCUMENT_DELETED"
    INDEX_STARTED = "INDEX_STARTED"
    AUDIT_EXPORTED = "AUDIT_EXPORTED"
    AUDIT_PURGED = "AUDIT_PURGED"


def record(
    db: Session,
    action: AuditAction,
    status: AuditStatus,
    *,
    detail: str,
    ip_address: str | None,
    user: User | None = None,
    username: str | None = None,
    documents: list[str] | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user.user_id if user else None,
            username_snapshot=user.username if user else username,
            action=action,
            detail=detail,
            documents=documents,
            ip_address=ip_address,
            status=status,
        )
    )
    db.flush()
