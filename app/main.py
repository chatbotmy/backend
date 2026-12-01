"""Titik masuk aplikasi FastAPI."""

from fastapi import FastAPI

from app.controllers import auth_controller, health_controller
from app.core.errors import register_error_handlers
from app.core.middleware import security_middleware


def create_app() -> FastAPI:
    app = FastAPI(
        title="SCCA Backend",
        description="API Sistem Chatbot Cerdas & Aman",
        version="0.2.0",
    )
    register_error_handlers(app)
    app.middleware("http")(security_middleware)
    app.include_router(health_controller.router, prefix="/api")
    app.include_router(auth_controller.router, prefix="/api")
    return app


app = create_app()
