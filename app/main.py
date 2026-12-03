"""Titik masuk aplikasi FastAPI."""

from fastapi import FastAPI

from app.controllers import (
    audit_controller,
    auth_controller,
    chat_controller,
    classification_controller,
    document_controller,
    health_controller,
    index_controller,
    metrics_controller,
    role_controller,
    user_controller,
)
from app.core.body_limit import BodyLimitMiddleware
from app.core.errors import register_error_handlers
from app.core.middleware import security_middleware


def create_app() -> FastAPI:
    app = FastAPI(
        title="SCCA Backend",
        description="API Sistem Chatbot Cerdas & Aman",
        version="0.6.0",
    )
    register_error_handlers(app)
    app.add_middleware(BodyLimitMiddleware)
    app.middleware("http")(security_middleware)
    app.include_router(health_controller.router, prefix="/api")
    app.include_router(auth_controller.router, prefix="/api")
    app.include_router(chat_controller.router, prefix="/api")
    app.include_router(classification_controller.router, prefix="/api")
    app.include_router(role_controller.router, prefix="/api")
    app.include_router(user_controller.router, prefix="/api")
    app.include_router(document_controller.router, prefix="/api")
    app.include_router(index_controller.router, prefix="/api")
    app.include_router(audit_controller.router, prefix="/api")
    app.include_router(metrics_controller.router, prefix="/api")
    return app


app = create_app()
