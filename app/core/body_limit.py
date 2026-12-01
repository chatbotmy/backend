"""Batas ukuran body, termasuk body tanpa Content-Length."""

from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings

MAX_BODY_BYTES = 1024 * 1024
FORM_OVERHEAD_BYTES = 64 * 1024
UPLOAD_ROUTE = ("POST", "/api/admin/documents")
TOO_LARGE = "Ukuran data yang dikirim terlalu besar."


def get_limit(scope: Scope) -> int:
    if (scope["method"], scope["path"]) == UPLOAD_ROUTE:
        return get_settings().max_upload_bytes + FORM_OVERHEAD_BYTES
    return MAX_BODY_BYTES


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = get_limit(scope)
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        if declared.isdigit() and int(declared) > limit:
            await JSONResponse({"message": TOO_LARGE}, 413)(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, TOO_LARGE)
            return message

        await self.app(scope, limited_receive, send)
