"""Dasbor kesehatan sistem (UC-09). Terbuka untuk administrator dan auditor."""

from fastapi import APIRouter

from app.core.dependencies import DbSession, Overseer
from app.schemas.audit import MetricsResponse
from app.schemas.auth import MessageResponse
from app.services import monitoring_service

router = APIRouter(
    prefix="/metrics",
    tags=["Monitoring"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)


@router.get("")
def on_load_metrics(db: DbSession, current: Overseer) -> MetricsResponse:
    return monitoring_service.collect(db)
