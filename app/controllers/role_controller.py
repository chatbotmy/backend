"""AdminController (DPPL C-003): peran dan izin (UC-07)."""

from fastapi import APIRouter

from app.core.dependencies import Admin, DbSession
from app.schemas.admin import RoleResponse
from app.schemas.auth import MessageResponse
from app.services import role_service

router = APIRouter(
    prefix="/admin/roles",
    tags=["Admin: Peran"],
    responses={401: {"model": MessageResponse}, 403: {"model": MessageResponse}},
)


@router.get("")
def on_load_role_list(db: DbSession, current: Admin) -> list[RoleResponse]:
    return [RoleResponse.from_role(role) for role in role_service.list_roles(db)]
