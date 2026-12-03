"""ChatController (DPPL C-002): pertanyaan, riwayat, dan umpan balik. Khusus karyawan."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse

from app.core.dependencies import ClientIp, DbSession, require_types
from app.models import UserType
from app.schemas.auth import MessageResponse
from app.schemas.chat import (
    RATINGS,
    ChatMessageResponse,
    FeedbackRequest,
    FeedbackResponse,
    HistoryDetailResponse,
    HistoryListResponse,
    HistoryResponse,
    QuestionFailedResponse,
    QuestionRequest,
    QuestionResponse,
)
from app.services import chat_service, history_service
from app.services.auth_service import CurrentUser
from app.services.embedding import Embedder, get_embedder
from app.services.rag_service import AnswerGenerator, get_answer_generator

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)

Karyawan = Annotated[CurrentUser, Depends(require_types(UserType.KARYAWAN))]
Generator = Annotated[AnswerGenerator, Depends(get_answer_generator)]
Embedding = Annotated[Embedder, Depends(get_embedder)]
NOT_FOUND = {404: {"model": MessageResponse}}


def history_not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Percakapan tidak ditemukan.")


@router.post(
    "",
    responses={
        **NOT_FOUND,
        429: {"model": MessageResponse},
        503: {"model": QuestionFailedResponse},
    },
)
def on_send_question(
    body: QuestionRequest,
    db: DbSession,
    current: Karyawan,
    embedder: Embedding,
    generate: Generator,
    ip_address: ClientIp,
) -> QuestionResponse:
    try:
        message = chat_service.ask(
            db, current, body.question, body.history_id, embedder, generate, ip_address
        )
    except chat_service.HistoryNotFoundError as error:
        db.commit()
        raise history_not_found() from error
    except chat_service.QuestionFailedError as error:
        db.commit()
        failed = QuestionFailedResponse(
            message="Jawaban belum dapat disusun. Silakan coba lagi nanti.",
            history_id=error.history_id,
            message_id=error.message_id,
        )
        return JSONResponse(
            failed.model_dump(mode="json", by_alias=True), status.HTTP_503_SERVICE_UNAVAILABLE
        )
    result = QuestionResponse(
        history_id=message.history_id, message=ChatMessageResponse.from_message(message)
    )
    db.commit()
    return result


@router.get("/history")
def on_load_history_list(
    db: DbSession,
    current: Karyawan,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> HistoryListResponse:
    items, total = history_service.list_histories(db, current.user.user_id, limit, offset)
    return HistoryListResponse(
        items=[HistoryResponse.from_history(history) for history in items], total=total
    )


@router.get("/history/{history_id}", responses=NOT_FOUND)
def on_select_history_item(
    history_id: uuid.UUID, db: DbSession, current: Karyawan
) -> HistoryDetailResponse:
    history = history_service.get_detail(db, history_id, current.user.user_id)
    if history is None:
        raise history_not_found()
    return HistoryDetailResponse(
        **HistoryResponse.from_history(history).model_dump(),
        messages=[ChatMessageResponse.from_message(message) for message in history.messages],
    )


@router.delete("/history/{history_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def on_delete_history(
    history_id: uuid.UUID, db: DbSession, current: Karyawan, ip_address: ClientIp
) -> None:
    try:
        chat_service.delete_history(db, current, history_id, ip_address)
    except chat_service.HistoryNotFoundError as error:
        raise history_not_found() from error
    db.commit()


@router.put(
    "/messages/{message_id}/feedback",
    responses={**NOT_FOUND, 409: {"model": MessageResponse}},
)
def on_give_feedback(
    message_id: uuid.UUID, body: FeedbackRequest, db: DbSession, current: Karyawan
) -> FeedbackResponse:
    message = history_service.find_message(db, message_id, current.user.user_id)
    if message is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pesan tidak ditemukan.")
    if message.answer_text is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Pesan ini belum memiliki jawaban.")
    history_service.set_feedback(message, RATINGS.get(body.rating))
    db.commit()
    return FeedbackResponse(message_id=message_id, feedback=body.rating)
