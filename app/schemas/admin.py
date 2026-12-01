"""Bentuk request dan response administrasi, mengikuti store admin di frontend."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from app.models import ClassificationLevel, DocumentClassification, Role, User
from app.schemas.auth import CamelModel
from app.schemas.common import ClassificationIds, Description, initials, one_line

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
