"""Seluruh entity, diimpor di sini agar terdaftar pada Base.metadata."""

from app.models.access import (
    ClassificationLevel,
    DocumentClassification,
    Role,
    RolePermission,
    User,
    UserSession,
    UserType,
)
from app.models.base import Base
from app.models.chat import ChatHistory, ChatMessage, FeedbackRating, MessageSource
from app.models.document import (
    EMBEDDING_DIMENSION,
    Document,
    DocumentChunk,
    IndexJob,
    IndexStatus,
    JobStatus,
    document_classification_map,
)
from app.models.system import AuditLog, AuditStatus, SystemMetric

__all__ = [
    "EMBEDDING_DIMENSION",
    "AuditLog",
    "AuditStatus",
    "Base",
    "ChatHistory",
    "ChatMessage",
    "ClassificationLevel",
    "Document",
    "DocumentChunk",
    "DocumentClassification",
    "FeedbackRating",
    "IndexJob",
    "IndexStatus",
    "JobStatus",
    "MessageSource",
    "Role",
    "RolePermission",
    "SystemMetric",
    "User",
    "UserSession",
    "UserType",
    "document_classification_map",
]
