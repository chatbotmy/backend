"""Pengelolaan dokumen oleh administrator (UC-08)."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.dependencies import Admin, DbSession
from app.schemas.admin import (
    DocumentListResponse,
    DocumentResponse,
)
from app.schemas.auth import MessageResponse
from app.schemas.common import PathId, SearchText
from app.services import document_service

router = APIRouter(
    prefix="/admin/documents",
    tags=["Admin: Dokumen"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)


@router.get("")
def on_load_document_list(
    db: DbSession,
    current: Admin,
    search: SearchText = "",
    classification_id: Annotated[PathId | None, Query(alias="classificationId")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> DocumentListResponse:
    items, total = document_service.list_documents(
        db, search=search, classification_id=classification_id, limit=limit, offset=offset
    )
    return DocumentListResponse(
        items=[DocumentResponse.from_document(document) for document in items], total=total
    )
