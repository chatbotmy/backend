"""Pengelolaan akun karyawan oleh administrator."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.core.dependencies import Admin, ClientIp, DbSession
from app.schemas.admin import (
    EmployeeCreateRequest,
    EmployeeListResponse,
    EmployeeResponse,
    EmployeeUpdateRequest,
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


@router.post("", status_code=status.HTTP_201_CREATED, responses={409: {"model": MessageResponse}})
def on_add_user(
    body: EmployeeCreateRequest, db: DbSession, current: Admin, ip_address: ClientIp
) -> EmployeeResponse:
    user = user_service.add_employee(db, current, body, ip_address)
    result = EmployeeResponse.from_user(user)
    db.commit()
    return result


@router.put(
    "/{user_id}",
    responses={404: {"model": MessageResponse}, 409: {"model": MessageResponse}},
)
def on_update_user(
    user_id: uuid.UUID,
    body: EmployeeUpdateRequest,
    db: DbSession,
    current: Admin,
    ip_address: ClientIp,
) -> EmployeeResponse:
    user = user_service.update_employee(db, current, user_id, body, ip_address)
    result = EmployeeResponse.from_user(user)
    db.commit()
    return result


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": MessageResponse}},
)
def on_delete_user(user_id: uuid.UUID, db: DbSession, current: Admin, ip_address: ClientIp) -> None:
    user_service.delete_employee(db, current, user_id, ip_address)
    db.commit()
