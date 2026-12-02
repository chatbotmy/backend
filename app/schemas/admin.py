"""Bentuk request dan response administrasi, mengikuti store admin di frontend."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, SecretStr

from app.core.security import is_valid_password
from app.models import ClassificationLevel, Document, DocumentClassification, IndexJob, Role, User
from app.schemas.auth import CamelModel
from app.schemas.common import BodyId, ClassificationIds, Description, initials, one_line

USERNAME_REGEX = re.compile(r"[a-zA-Z0-9_]{4,15}")
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

Level = Literal["Low", "Medium", "High", "Critical"]
Status = Literal["Aktif", "Nonaktif"]


class ClassificationItem(CamelModel):
    classification_id: int
    name: str
    level: Level

    @classmethod
    def from_rows(cls, rows: list[DocumentClassification]) -> "list[ClassificationItem]":
        return [
            cls(classification_id=row.classification_id, name=row.name, level=row.level.title())
            for row in sorted(rows, key=lambda row: row.classification_id)
        ]


class ClassificationResponse(ClassificationItem):
    description: str | None
    document_count: int

    @classmethod
    def from_row(cls, row: DocumentClassification, document_count: int) -> "ClassificationResponse":
        return cls(
            classification_id=row.classification_id,
            name=row.name,
            level=row.level.title(),
            description=row.description,
            document_count=document_count,
        )


class ClassificationRequest(CamelModel):
    name: Annotated[str, AfterValidator(one_line), Field(min_length=1, max_length=50)]
    description: Description = None
    level: Level = "Medium"

    def get_level(self) -> ClassificationLevel:
        return ClassificationLevel(self.level.upper())


class RoleMember(CamelModel):
    user_id: uuid.UUID
    name: str
    email: str
    initial: str


class RoleResponse(CamelModel):
    role_id: int
    name: str
    description: str | None
    permissions: list[ClassificationItem]
    members: list[RoleMember]

    @classmethod
    def from_role(cls, role: Role) -> "RoleResponse":
        members = [user for user in role.users if user.deleted_at is None]
        return cls(
            role_id=role.role_id,
            name=role.role_name,
            description=role.description,
            permissions=ClassificationItem.from_rows(role.permissions),
            members=[
                RoleMember(
                    user_id=user.user_id,
                    name=user.full_name,
                    email=user.email,
                    initial=initials(user.full_name),
                )
                for user in sorted(members, key=lambda user: user.full_name.lower())
            ],
        )


class RoleRequest(CamelModel):
    name: Annotated[str, AfterValidator(one_line), Field(min_length=1, max_length=100)]
    description: Description = None
    classification_ids: ClassificationIds


class EmployeeResponse(CamelModel):
    user_id: uuid.UUID
    name: str
    username: str
    email: str
    role_id: int
    role: str
    department: str | None
    status: Status
    join_date: datetime
    last_login_at: datetime | None
    initial: str

    @classmethod
    def from_user(cls, user: User) -> "EmployeeResponse":
        return cls(
            user_id=user.user_id,
            name=user.full_name,
            username=user.username,
            email=user.email,
            role_id=user.role_id,
            role=user.role.role_name,
            department=user.department,
            status="Aktif" if user.is_active else "Nonaktif",
            join_date=user.created_at,
            last_login_at=user.last_login_at,
            initial=initials(user.full_name),
        )


class EmployeeListResponse(CamelModel):
    items: list[EmployeeResponse]
    total: int


def check_pattern(pattern: re.Pattern[str], message: str) -> AfterValidator:
    def check(value: str) -> str:
        value = value.strip()
        if not pattern.fullmatch(value):
            raise ValueError(message)
        return value

    return AfterValidator(check)


def check_password(value: SecretStr) -> SecretStr:
    if not is_valid_password(value.get_secret_value()):
        raise ValueError("Password minimal 8 karakter dengan kombinasi huruf dan angka")
    return value


class EmployeeFields(CamelModel):
    name: Annotated[str, AfterValidator(one_line), Field(min_length=1, max_length=150)]
    email: Annotated[
        str, check_pattern(EMAIL_REGEX, "Format email tidak valid"), Field(max_length=254)
    ]
    role_id: BodyId
    department: Annotated[str, AfterValidator(one_line), Field(max_length=100)] | None = None


class EmployeeCreateRequest(EmployeeFields):
    username: Annotated[
        str, check_pattern(USERNAME_REGEX, "Username wajib 4-15 karakter huruf, angka, underscore")
    ]
    password: Annotated[SecretStr, AfterValidator(check_password)]


class EmployeeUpdateRequest(EmployeeFields):
    status: Status


class DocumentResponse(CamelModel):
    document_id: uuid.UUID
    name: str
    type: str
    size_bytes: int
    classifications: list[ClassificationItem]
    index_status: str
    indexed_at: datetime | None
    uploaded_at: datetime

    @classmethod
    def from_document(cls, document: Document) -> "DocumentResponse":
        return cls(
            document_id=document.document_id,
            name=document.file_name,
            type=document.file_type,
            size_bytes=document.file_size_bytes,
            classifications=ClassificationItem.from_rows(document.classifications),
            index_status=document.index_status,
            indexed_at=document.indexed_at,
            uploaded_at=document.uploaded_at,
        )


class DocumentListResponse(CamelModel):
    items: list[DocumentResponse]
    total: int


class DocumentUploadFields(CamelModel):
    classification_ids: Annotated[
        list[Annotated[int, Field(ge=1, le=2_147_483_647)]], Field(min_length=1, max_length=100)
    ]
    name: Annotated[str, Field(max_length=1000)] | None = None


class DocumentUpdateRequest(CamelModel):
    classification_ids: Annotated[ClassificationIds, Field(min_length=1)]


class IndexJobResponse(CamelModel):
    job_id: uuid.UUID
    status: str
    documents_processed: int
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None

    @classmethod
    def from_job(cls, job: IndexJob) -> "IndexJobResponse":
        return cls(
            job_id=job.job_id,
            status=job.status,
            documents_processed=job.documents_processed,
            error_message=job.error_message,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )
