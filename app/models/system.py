"""Entity audit dan pemantauan (Week 5 tabel 2.12 dan 2.13)."""

import uuid
from enum import StrEnum

from sqlalchemy import BigInteger, ForeignKey, Identity, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, pg_enum


class AuditStatus(StrEnum):
    BERHASIL = "BERHASIL"
    GAGAL = "GAGAL"
    WARNING = "WARNING"


class AuditLog(Base):
    __tablename__ = "audit_logs"

    log_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), index=True
    )
    username_snapshot: Mapped[str | None] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(50), index=True)
    detail: Mapped[str | None] = mapped_column(Text)
    documents: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    status: Mapped[AuditStatus] = mapped_column(pg_enum(AuditStatus, "audit_status"))
    created_at: Mapped[CreatedAt] = mapped_column(index=True)


class SystemMetric(Base):
    __tablename__ = "system_metrics"

    metric_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    recorded_at: Mapped[CreatedAt] = mapped_column(index=True)
    active_users: Mapped[int] = mapped_column(server_default="0")
    database_status: Mapped[str] = mapped_column(String(20))
    vector_db_status: Mapped[str] = mapped_column(String(20))
    llm_status: Mapped[str] = mapped_column(String(20))
    avg_response_ms: Mapped[int | None]
    documents_indexed: Mapped[int] = mapped_column(server_default="0")
