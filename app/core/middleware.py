"""Pemeriksaan origin dan header keamanan."""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.core.config import get_settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def is_origin_allowed(request: Request) -> bool:
    if request.method in SAFE_METHODS:
        return True
    settings = get_settings()
    origin = request.headers.get("origin")
    if origin is None:
        # Browser selalu mengirim Origin pada mutasi. Tanpa Origin berarti bukan
        # browser, yang hanya diizinkan saat development.
        return not settings.is_production
    return origin in settings.app_origins


async def security_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if is_origin_allowed(request):
        response = await call_next(request)
    else:
        response = JSONResponse({"message": "Permintaan dari origin tidak diizinkan."}, 403)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response
