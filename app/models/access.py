"""Entity pengguna dan hak akses (Week 5 tabel 2.1 sampai 2.5)."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Identity, String, Text
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAt, Timestamp, UpdatedAt, UuidPk, pg_enum


class UserType(StrEnum):
    KARYAWAN = "KARYAWAN"
    ADMINISTRATOR = "ADMINISTRATOR"
    AUDITOR = "AUDITOR"


class ClassificationLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.role_id", ondelete="CASCADE"), primary_key=True
    )
    classification_id: Mapped[int] = mapped_column(
        ForeignKey("document_classifications.classification_id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (CheckConstraint("length(role_name) <= 100", name="chk_roles_name_length"),)

    role_id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    role_name: Mapped[str] = mapped_column(CITEXT, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    permissions: Mapped[list["DocumentClassification"]] = relationship(
        secondary="role_permissions", passive_deletes=True
    )
    users: Mapped[list["User"]] = relationship(back_populates="role", passive_deletes="all")


class DocumentClassification(Base):
    __tablename__ = "document_classifications"
    __table_args__ = (
        CheckConstraint("length(name) <= 50", name="chk_classifications_name_length"),
    )

    classification_id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(CITEXT, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    level: Mapped[ClassificationLevel] = mapped_column(
        pg_enum(ClassificationLevel, "classification_level"),
        server_default=ClassificationLevel.MEDIUM.value,
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("length(username) <= 100", name="chk_users_username_length"),
        CheckConstraint("length(email) <= 254", name="chk_users_email_length"),
        # Hanya karyawan yang punya role, sehingga admin dan auditor
        # tidak pernah mendapat akses isi dokumen (SKPL 2.3).
        CheckConstraint("(user_type = 'KARYAWAN') = (role_id IS NOT NULL)", name="chk_users_role"),
    )

    user_id: Mapped[UuidPk]
    username: Mapped[str] = mapped_column(CITEXT, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    department: Mapped[str | None] = mapped_column(String(100))
    user_type: Mapped[UserType] = mapped_column(
        pg_enum(UserType, "user_type"), server_default=UserType.KARYAWAN.value
    )
    role_id: Mapped[int | None] = mapped_column(
        ForeignKey("roles.role_id", ondelete="RESTRICT"), index=True
    )
    is_active: Mapped[bool] = mapped_column(server_default="true")
    last_login_at: Mapped[Timestamp | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]
    deleted_at: Mapped[Timestamp | None]

    role: Mapped[Role | None] = relationship(back_populates="users")


class UserSession(Base):
    __tablename__ = "user_sessions"

    session_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(255), unique=True)
    ip_address: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[CreatedAt]
    expires_at: Mapped[Timestamp] = mapped_column(index=True)
    revoked_at: Mapped[Timestamp | None]

    user: Mapped[User] = relationship()

    def is_valid(self, now: datetime) -> bool:
        return self.revoked_at is None and now < self.expires_at
