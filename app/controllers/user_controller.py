"""Pengelolaan akun karyawan oleh administrator."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.dependencies import Admin, DbSession
from app.schemas.admin import (
    EmployeeListResponse,
    EmployeeResponse,
    Status,
)
from app.schemas.auth import MessageResponse
from app.schemas.common import PathId, SearchText
from app.services import user_service

router = APIRouter(
    prefix="/admin/users",
    tags=["Admin: Pengguna"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)


@router.get("")
def on_load_user_list(
    db: DbSession,
    current: Admin,
    search: SearchText = "",
    role_id: Annotated[PathId | None, Query(alias="roleId")] = None,
    status: Status | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> EmployeeListResponse:
    items, total = user_service.list_employees(
        db,
        search=search,
        role_id=role_id,
        is_active=None if status is None else status == "Aktif",
        limit=limit,
        offset=offset,
    )
    return EmployeeListResponse(
        items=[EmployeeResponse.from_user(user) for user in items], total=total
    )
