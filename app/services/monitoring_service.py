"""Metrik kesehatan sistem (UC-09, FR-ADMIN-002). Semua jendela waktu memakai jam database."""

import time
from datetime import timedelta

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    AuditLog,
    AuditStatus,
    ChatMessage,
    Document,
    DocumentChunk,
    FeedbackRating,
    IndexStatus,
    User,
    UserSession,
)
from app.schemas.audit import (
    ActivityMetric,
    DatabaseMetric,
    DocumentMetric,
    LlmMetric,
    MetricsResponse,
    ResponseTimeMetric,
    VectorDbMetric,
)
from app.services.audit_service import AuditAction

RECENT_QUERIES = 20
RECENT_WINDOW = timedelta(hours=1)
ACTIVITY_WINDOW = timedelta(hours=24)


def collect(db: Session) -> MetricsResponse:
    return MetricsResponse(
        generated_at=db.scalar(select(func.now())),
        active_users=_active_users(db),
        database=_database(db),
        vector_db=_vector_db(db),
        llm=_llm(db),
        response_time=_response_time(db),
        documents=_documents(db),
        last24h=_activity(db),
    )


def _active_users(db: Session) -> int:
    return db.scalar(
        select(func.count(func.distinct(UserSession.user_id)))
        .join(User, User.user_id == UserSession.user_id)
        .where(
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > func.now(),
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    )


def _database(db: Session) -> DatabaseMetric:
    started = time.perf_counter()
    db.execute(text("SELECT 1"))
    return DatabaseMetric(
        status="Online", latency_ms=round((time.perf_counter() - started) * 1000, 2)
    )


def _vector_db(db: Session) -> VectorDbMetric:
    model = get_settings().embedding_model
    current, stale = db.execute(
        select(
            func.count().filter(DocumentChunk.embedding_model == model),
            func.count().filter(DocumentChunk.embedding_model.is_distinct_from(model)),
        )
    ).one()
    failed = db.scalar(select(func.count()).where(Document.index_status == IndexStatus.FAILED))
    if current == 0:
        status = "Empty"
    elif stale or failed:
        status = "Degraded"
    else:
        status = "Healthy"
    return VectorDbMetric(status=status, embedding_model=model, chunks=current, stale_chunks=stale)


def _llm(db: Session) -> LlmMetric:
    settings = get_settings()
    recent = (
        select(AuditLog.status)
        .where(
            AuditLog.action == AuditAction.QUERY,
            AuditLog.created_at > func.now() - RECENT_WINDOW,
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.log_id.desc())
        .limit(RECENT_QUERIES)
        .subquery()
    )
    queries, failures = db.execute(
        select(func.count(), func.count().filter(recent.c.status == AuditStatus.GAGAL))
    ).one()
    if settings.llm_api_key is None:
        status = "Not configured"
    elif failures and failures * 2 >= queries:
        status = "Error"
    elif failures:
        status = "Degraded"
    else:
        status = "Running"
    return LlmMetric(
        status=status,
        model=settings.llm_model,
        recent_queries=queries,
        recent_failures=failures,
    )


def _response_time(db: Session) -> ResponseTimeMetric:
    average, p95, samples = db.execute(
        select(
            func.avg(ChatMessage.response_time_ms),
            func.percentile_cont(0.95).within_group(ChatMessage.response_time_ms),
            func.count(ChatMessage.response_time_ms),
        ).where(
            ChatMessage.response_time_ms.is_not(None),
            ChatMessage.created_at > func.now() - ACTIVITY_WINDOW,
        )
    ).one()
    return ResponseTimeMetric(
        average_ms=None if average is None else round(average),
        p95_ms=None if p95 is None else round(p95),
        samples=samples,
    )


def _documents(db: Session) -> DocumentMetric:
    counts = dict.fromkeys(IndexStatus, 0)
    counts.update(
        {
            status: total
            for status, total in db.execute(
                select(Document.index_status, func.count()).group_by(Document.index_status)
            )
        }
    )
    return DocumentMetric(
        total=sum(counts.values()),
        indexed=counts[IndexStatus.INDEXED],
        pending=counts[IndexStatus.PENDING],
        indexing=counts[IndexStatus.INDEXING],
        failed=counts[IndexStatus.FAILED],
    )


def _activity(db: Session) -> ActivityMetric:
    since = func.now() - ACTIVITY_WINDOW

    def audits(action: AuditAction, status: AuditStatus | None = None):
        condition = and_(AuditLog.action == action, AuditLog.created_at > since)
        if status is not None:
            condition = and_(condition, AuditLog.status == status)
        return func.count().filter(condition)

    row = db.execute(
        select(
            audits(AuditAction.QUERY),
            audits(AuditAction.QUERY, AuditStatus.BERHASIL),
            audits(AuditAction.QUERY, AuditStatus.WARNING),
            audits(AuditAction.QUERY, AuditStatus.GAGAL),
            audits(AuditAction.ACCESS_DENIED),
            audits(AuditAction.LOGIN_ATTEMPT, AuditStatus.GAGAL),
        ).where(AuditLog.created_at > since)
    ).one()
    likes, dislikes = db.execute(
        select(
            func.count().filter(ChatMessage.feedback_rating == FeedbackRating.LIKE),
            func.count().filter(ChatMessage.feedback_rating == FeedbackRating.DISLIKE),
        ).where(ChatMessage.feedback_timestamp > since)
    ).one()
    return ActivityMetric(
        questions=row[0],
        answered=row[1],
        not_found=row[2],
        failed=row[3],
        likes=likes,
        dislikes=dislikes,
        access_denied=row[4],
        failed_logins=row[5],
    )
