"""AdminController (DPPL C-003): klasifikasi dokumen dan izin akses."""

from fastapi import APIRouter

from app.core.dependencies import Admin, DbSession
from app.schemas.admin import ClassificationResponse
from app.schemas.auth import MessageResponse
from app.services import classification_service

router = APIRouter(
    prefix="/admin/classifications",
    tags=["Admin: Klasifikasi"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)


@router.get("")
def on_load_classification_list(db: DbSession, current: Admin) -> list[ClassificationResponse]:
    return [
        ClassificationResponse.from_row(row, total)
        for row, total in classification_service.list_classifications(db)
    ]
