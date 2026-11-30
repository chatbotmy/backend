"""Bentuk request dan response autentikasi, mengikuti authStore di frontend."""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints
from pydantic.alias_generators import to_camel

from app.models import User, UserType

ROLE_TYPES = {
    UserType.KARYAWAN: "user",
    UserType.ADMINISTRATOR: "admin",
    UserType.AUDITOR: "auditor",
}
ROLE_LABELS = {
    UserType.ADMINISTRATOR: "System Administrator",
    UserType.AUDITOR: "Auditor Kepatuhan",
}
REDIRECTS = {
    UserType.KARYAWAN: "/chat",
    UserType.ADMINISTRATOR: "/admin/metrics",
    UserType.AUDITOR: "/audit/logs",
}


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class LoginRequest(BaseModel):
    # Karakter NUL ditolak karena tidak dapat disimpan PostgreSQL.
    username: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]+$"
        ),
    ]
    password: Annotated[str, StringConstraints(min_length=1, max_length=1024)]


class UserResponse(CamelModel):
    user_id: uuid.UUID
    username: str
    name: str
    email: str
    department: str | None
    role: str
    role_type: Literal["user", "admin", "auditor"]
    initial: str

    @classmethod
    def from_user(cls, user: User) -> "UserResponse":
        return cls(
            user_id=user.user_id,
            username=user.username,
            name=user.full_name,
            email=user.email,
            department=user.department,
            role=user.role.role_name if user.role else ROLE_LABELS[user.user_type],
            role_type=ROLE_TYPES[user.user_type],
            initial="".join(word[0] for word in user.full_name.split()[:2]).upper(),
        )


class LoginResponse(CamelModel):
    user: UserResponse
    redirect_to: str


class MessageResponse(BaseModel):
    message: str
