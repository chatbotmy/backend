"""Dependency FastAPI untuk autentikasi dan pembatasan jenis pengguna."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core import client_ip
from app.core.config import get_settings
from app.core.database import get_db
from app.models import AuditStatus, UserType
from app.services import audit_service, auth_service
from app.services.audit_service import AuditAction
from app.services.auth_service import CurrentUser

COOKIE_NAME = "scca_session"

DbSession = Annotated[Session, Depends(get_db)]
SessionToken = Annotated[str | None, Cookie(alias=COOKIE_NAME, include_in_schema=False)]


def get_client_ip(request: Request) -> str:
    return client_ip.resolve(
        request.client.host if request.client else None,
        request.headers.getlist("x-forwarded-for"),
        get_settings().trusted_proxies,
    )


ClientIp = Annotated[str, Depends(get_client_ip)]


def require_user(db: DbSession, token: SessionToken = None) -> CurrentUser:
    current = auth_service.authenticate(db, token)
    if current is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Sesi tidak valid. Silakan login kembali."
        )
    return current


AuthenticatedUser = Annotated[CurrentUser, Depends(require_user)]


def require_types(*allowed: UserType) -> Callable[..., CurrentUser]:
    """Hanya jenis pengguna tertentu yang boleh lewat. Penolakan dicatat di audit log."""

    def dependency(
        request: Request, db: DbSession, current: AuthenticatedUser, ip_address: ClientIp
    ) -> CurrentUser:
        if current.user.user_type not in allowed:
            audit_service.record(
                db,
                AuditAction.ACCESS_DENIED,
                AuditStatus.GAGAL,
                detail=f"{request.method} {request.url.path[:500]}",
                ip_address=ip_address,
                user=current.user,
            )
            db.commit()
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Anda tidak memiliki akses.")
        return current

    return dependency


Admin = Annotated[CurrentUser, Depends(require_types(UserType.ADMINISTRATOR))]
Overseer = Annotated[CurrentUser, Depends(require_types(UserType.ADMINISTRATOR, UserType.AUDITOR))]
