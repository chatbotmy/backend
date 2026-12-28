"""Pengelolaan dokumen oleh administrator (UC-08)."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated, BinaryIO

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import Engine
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from app.core.dependencies import Admin, ClientIp, DbSession
from app.core.exceptions import InvalidInputError
from app.schemas.admin import (
    DocumentListResponse,
    DocumentResponse,
    DocumentUpdateRequest,
    DocumentUploadFields,
    IndexJobResponse,
)
from app.schemas.auth import MessageResponse
from app.schemas.common import PathId, SearchText
from app.services import (
    classification_service,
    document_service,
    document_storage,
    file_type,
    indexing_service,
)
from app.services.embedding import Embedder, get_embedder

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


UPLOAD_SCHEMA = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file", "classificationIds"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "classificationIds": {"type": "array", "items": {"type": "integer"}},
                        "name": {"type": "string"},
                    },
                },
                "encoding": {"classificationIds": {"style": "form", "explode": True}},
            }
        },
    }
}


@dataclass(frozen=True)
class Upload:
    file: BinaryIO
    original_filename: str
    name: str
    classification_ids: list[int]


async def read_upload(request: Request, current: Admin) -> AsyncIterator[Upload]:
    """Form dibaca setelah login diperiksa, agar berkas anonim tidak ditulis ke disk."""
    try:
        form = await request.form(max_files=1, max_fields=101)
    except HTTPException as error:
        if error.status_code != 400:
            raise
        raise InvalidInputError("Data yang dikirim tidak valid.", "file") from error
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise InvalidInputError("Berkas wajib dipilih.", "file")
        try:
            fields = DocumentUploadFields.model_validate(
                {"classificationIds": form.getlist("classificationIds"), "name": form.get("name")}
            )
        except ValidationError as error:
            raise RequestValidationError(
                [item | {"loc": ("body", *item["loc"])} for item in error.errors()]
            ) from error
        original_filename = file_type.clean_file_name(file.filename)
        name = file_type.clean_file_name(fields.name or original_filename)
        yield Upload(file.file, original_filename, name, fields.classification_ids)
    finally:
        await form.close()


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={413: {"model": MessageResponse}},
    openapi_extra=UPLOAD_SCHEMA,
)
def on_add_document(
    upload: Annotated[Upload, Depends(read_upload)],
    db: DbSession,
    current: Admin,
    ip_address: ClientIp,
) -> DocumentResponse:
    classifications = classification_service.get_classifications(db, upload.classification_ids)
    detected = file_type.detect(upload.original_filename, upload.file)
    display_name = file_type.ensure_matching_extension(upload.name, detected)
    document_id = uuid.uuid4()
    with document_storage.saved(upload.file, document_id) as size:
        document = document_service.add_document(
            db,
            current,
            document_id=document_id,
            name=display_name,
            file_type=detected,
            size=size,
            classifications=classifications,
            ip_address=ip_address,
        )
        result = DocumentResponse.from_document(document)
        db.commit()
    return result


@router.get(
    "/{document_id}/file",
    response_class=FileResponse,
    responses={404: {"model": MessageResponse}},
)
def on_preview_document(
    document_id: uuid.UUID, db: DbSession, current: Admin, ip_address: ClientIp
) -> FileResponse:
    document, path = document_service.open_document(db, current, document_id, ip_address)
    response = FileResponse(
        path, media_type=file_type.MEDIA_TYPES[document.file_type], filename=document.file_name
    )
    db.commit()
    return response


@router.put("/{document_id}", responses={404: {"model": MessageResponse}})
def on_update_document(
    document_id: uuid.UUID,
    body: DocumentUpdateRequest,
    db: DbSession,
    current: Admin,
    ip_address: ClientIp,
) -> DocumentResponse:
    document = document_service.update_classifications(
        db, current, document_id, body.classification_ids, ip_address
    )
    result = DocumentResponse.from_document(document)
    db.commit()
    return result


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": MessageResponse}},
)
def on_delete_document(
    document_id: uuid.UUID, db: DbSession, current: Admin, ip_address: ClientIp
) -> None:
    document_service.delete_document(db, current, document_id, ip_address)


@router.post(
    "/index",
    status_code=status.HTTP_202_ACCEPTED,
    responses={409: {"model": MessageResponse}},
)
def on_refresh_index(
    db: DbSession,
    current: Admin,
    engine: Annotated[Engine, Depends(indexing_service.get_index_engine)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    ip_address: ClientIp,
) -> IndexJobResponse:
    job = indexing_service.start_job(engine, current, embedder, ip_address)
    db.rollback()
    return IndexJobResponse.from_job(job)
