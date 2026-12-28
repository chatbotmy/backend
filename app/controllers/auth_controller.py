"""AuthController (DPPL C-001): login, logout, dan status sesi."""

from fastapi import APIRouter, HTTPException, Response, status

from app.core.config import get_settings
from app.core.dependencies import (
    COOKIE_NAME,
    AuthenticatedUser,
    ClientIp,
    DbSession,
    SessionToken,
)
from app.schemas.auth import (
    REDIRECTS,
    LoginRequest,
    LoginResponse,
    MessageResponse,
    UserResponse,
)
from app.services import auth_service, login_limiter

router = APIRouter(tags=["Auth"])


@router.post(
    "/login",
    responses={
        401: {"model": MessageResponse},
        403: {"model": MessageResponse},
        429: {"model": MessageResponse},
    },
)
def on_login(
    body: LoginRequest,
    response: Response,
    db: DbSession,
    ip_address: ClientIp,
    token: SessionToken = None,
) -> LoginResponse:
    try:
        user, new_token = auth_service.login(db, body.username, body.password, ip_address)
    except auth_service.InactiveAccountError as error:
        db.commit()
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Akun Anda sedang dinonaktifkan. Silakan hubungi Administrator.",
        ) from error
    except auth_service.InvalidCredentialsError as error:
        db.commit()
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Login gagal, username atau password salah."
        ) from error
    except auth_service.TooManyAttemptsError as error:
        db.rollback()
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Terlalu banyak percobaan login. Coba lagi nanti.",
            headers={"Retry-After": str(int(login_limiter.WINDOW.total_seconds()))},
        ) from error

    previous = auth_service.authenticate(db, token)
    if previous:
        auth_service.revoke_session(db, previous.session_id)
    result = LoginResponse(user=UserResponse.from_user(user), redirect_to=REDIRECTS[user.user_type])
    db.commit()

    settings = get_settings()
    response.set_cookie(
        COOKIE_NAME,
        new_token,
        max_age=settings.session_minutes * 60,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
    )
    return result


@router.post("/logout", responses={401: {"model": MessageResponse}})
def on_logout(
    response: Response, db: DbSession, current: AuthenticatedUser, ip_address: ClientIp
) -> MessageResponse:
    auth_service.logout(db, current, ip_address)
    db.commit()
    response.delete_cookie(
        COOKIE_NAME, httponly=True, secure=get_settings().is_production, samesite="lax"
    )
    return MessageResponse(message="Berhasil keluar dari aplikasi.")


@router.get("/me", responses={401: {"model": MessageResponse}})
def get_me(current: AuthenticatedUser) -> UserResponse:
    return UserResponse.from_user(current.user)
