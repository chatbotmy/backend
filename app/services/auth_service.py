"""Verifikasi kredensial dan pengelolaan sesi (UC-01 sampai UC-03)."""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import DUMMY_PASSWORD_HASH, verify_password
from app.core.tokens import TokenClaims, create_token, decode_token, hash_token
from app.models import AuditStatus, User, UserSession
from app.services import audit_service, login_limiter
from app.services.audit_service import AuditAction


class InvalidCredentialsError(Exception):
    pass


class InactiveAccountError(Exception):
    pass


class TooManyAttemptsError(Exception):
    pass


@dataclass(frozen=True)
class CurrentUser:
    user: User
    session_id: uuid.UUID


def verify_credentials(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).options(joinedload(User.role)).where(User.username == username))
    matches = verify_password(password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if user is None or not matches or user.deleted_at is not None:
        return None
    if not user.is_active:
        raise InactiveAccountError
    return user


def login(db: Session, username: str, password: str, ip_address: str) -> tuple[User, str]:
    """Mengembalikan pengguna dan token. Pemanggil wajib commit, termasuk saat gagal."""
    if not login_limiter.try_lock(db, username, ip_address) or login_limiter.is_blocked(
        db, username, ip_address
    ):
        raise TooManyAttemptsError

    try:
        user = verify_credentials(db, username, password)
    except InactiveAccountError:
        audit_service.record(
            db,
            AuditAction.LOGIN_ATTEMPT,
            AuditStatus.GAGAL,
            detail="Akun non-aktif",
            ip_address=ip_address,
            username=username,
        )
        raise
    if user is None:
        _record_failure(db, username, ip_address)
        raise InvalidCredentialsError

    token = _create_session(db, user, ip_address)
    db.execute(
        update(User)
        .where(User.user_id == user.user_id)
        .values(last_login_at=func.now(), updated_at=User.updated_at)
    )
    audit_service.record(
        db,
        AuditAction.LOGIN_ATTEMPT,
        AuditStatus.BERHASIL,
        detail="Login berhasil",
        ip_address=ip_address,
        user=user,
    )
    return user, token


def _record_failure(db: Session, username: str, ip_address: str) -> None:
    audit_service.record(
        db,
        AuditAction.LOGIN_ATTEMPT,
        AuditStatus.GAGAL,
        detail="Username atau password salah",
        ip_address=ip_address,
        username=username,
    )
    if login_limiter.is_blocked(db, username, ip_address):
        audit_service.record(
            db,
            AuditAction.SECURITY_ALERT,
            AuditStatus.WARNING,
            detail="Batas percobaan login tercapai",
            ip_address=ip_address,
            username=username,
        )


def _create_session(db: Session, user: User, ip_address: str) -> str:
    issued_at = db.scalar(select(func.clock_timestamp()))
    expires_at = issued_at + timedelta(minutes=get_settings().session_minutes)
    claims = TokenClaims(session_id=uuid.uuid4(), user_id=user.user_id)
    token = create_token(claims, issued_at, expires_at)
    db.add(
        UserSession(
            session_id=claims.session_id,
            user_id=user.user_id,
            token_hash=hash_token(token),
            ip_address=ip_address,
            expires_at=expires_at,
        )
    )
    db.flush()
    return token


def authenticate(db: Session, token: str | None) -> CurrentUser | None:
    claims = decode_token(token) if token else None
    if claims is None:
        return None
    user = db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.user_id)
        .options(joinedload(User.role))
        .where(
            UserSession.session_id == claims.session_id,
            UserSession.user_id == claims.user_id,
            UserSession.token_hash == hash_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > func.clock_timestamp(),
            User.is_active,
            User.deleted_at.is_(None),
        )
    )
    return CurrentUser(user, claims.session_id) if user else None


def revoke_session(db: Session, session_id: uuid.UUID) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.session_id == session_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=func.clock_timestamp())
    )


def revoke_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=func.clock_timestamp())
    )


def logout(db: Session, current: CurrentUser, ip_address: str) -> None:
    revoke_session(db, current.session_id)
    audit_service.record(
        db,
        AuditAction.LOGOUT,
        AuditStatus.BERHASIL,
        detail="Logout berhasil",
        ip_address=ip_address,
        user=current.user,
    )
