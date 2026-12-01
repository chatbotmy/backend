"""AdminController (DPPL C-003): klasifikasi dokumen dan izin akses."""

from fastapi import APIRouter, status

from app.core.dependencies import Admin, ClientIp, DbSession
from app.schemas.admin import ClassificationRequest, ClassificationResponse
from app.schemas.auth import MessageResponse
from app.schemas.common import PathId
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


@router.post("", status_code=status.HTTP_201_CREATED, responses={409: {"model": MessageResponse}})
def on_add_classification(
    body: ClassificationRequest, db: DbSession, current: Admin, ip_address: ClientIp
) -> ClassificationResponse:
    row = classification_service.add_classification(db, current, body, ip_address)
    result = ClassificationResponse.from_row(row, 0)
    db.commit()
    return result


@router.delete(
    "/{classification_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": MessageResponse}, 409: {"model": MessageResponse}},
)
def on_delete_classification(
    classification_id: PathId, db: DbSession, current: Admin, ip_address: ClientIp
) -> None:
    classification_service.delete_classification(db, current, classification_id, ip_address)
    db.commit()
