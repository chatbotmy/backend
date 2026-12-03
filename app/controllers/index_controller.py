"""Riwayat proses indeks dokumen."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.dependencies import Admin, DbSession
from app.schemas.admin import IndexJobResponse
from app.schemas.auth import MessageResponse
from app.services import indexing_service

router = APIRouter(
    prefix="/admin/index-jobs",
    tags=["Admin: Dokumen"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)


@router.get("")
def on_load_index_jobs(
    db: DbSession, current: Admin, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[IndexJobResponse]:
    return [IndexJobResponse.from_job(job) for job in indexing_service.list_jobs(db, limit)]
