"""AdminController (DPPL C-003): peran dan izin (UC-07)."""

from fastapi import APIRouter, status

from app.core.dependencies import Admin, ClientIp, DbSession
from app.schemas.admin import RoleRequest, RoleResponse
from app.schemas.auth import MessageResponse
from app.schemas.common import PathId
from app.services import role_service

router = APIRouter(
    prefix="/admin/roles",
    tags=["Admin: Peran"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)


@router.get("")
def on_load_role_list(db: DbSession, current: Admin) -> list[RoleResponse]:
    return [RoleResponse.from_role(role) for role in role_service.list_roles(db)]


@router.post("", status_code=status.HTTP_201_CREATED, responses={409: {"model": MessageResponse}})
def on_add_role(
    body: RoleRequest, db: DbSession, current: Admin, ip_address: ClientIp
) -> RoleResponse:
    role = role_service.add_role(db, current, body, ip_address)
    result = RoleResponse.from_role(role)
    db.commit()
    return result


@router.put(
    "/{role_id}",
    responses={404: {"model": MessageResponse}, 409: {"model": MessageResponse}},
)
def on_update_role(
    role_id: PathId, body: RoleRequest, db: DbSession, current: Admin, ip_address: ClientIp
) -> RoleResponse:
    role = role_service.update_role(db, current, role_id, body, ip_address)
    result = RoleResponse.from_role(role)
    db.commit()
    return result


@router.delete(
    "/{role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": MessageResponse}, 409: {"model": MessageResponse}},
)
def on_delete_role(role_id: PathId, db: DbSession, current: Admin, ip_address: ClientIp) -> None:
    role_service.delete_role(db, current, role_id, ip_address)
    db.commit()
