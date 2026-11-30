"""Titik masuk aplikasi FastAPI."""

from fastapi import FastAPI

from app.controllers import health_controller

app = FastAPI(
    title="SCCA Backend",
    description="API Sistem Chatbot Cerdas & Aman",
    version="0.1.0",
)
app.include_router(health_controller.router, prefix="/api")
