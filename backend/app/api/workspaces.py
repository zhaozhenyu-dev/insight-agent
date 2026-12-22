from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import (
    WorkspaceAccess,
    get_current_user,
    get_workspace_access,
    require_workspace_permission,
)
from app.core.rbac import Permission, Role
from app.db.session import get_db
from app.models.identity import Membership, User
from app.schemas.workspace import (
    MemberCreate,
    MemberResponse,
    WorkspaceCreate,
    WorkspaceResponse,
)
from app.services.workspace_service import (
    ActiveUserNotFoundError,
    MemberRoleAssignmentError,
    WorkspaceMemberAlreadyExistsError,
    WorkspaceSlugAlreadyExistsError,
    add_workspace_member,
    create_workspace,
    list_workspaces_for_user,
)


router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])

require_manage_members = require_workspace_permission(
    Permission.MEMBERS_MANAGE
)
require_read_workspace = require_workspace_permission(
    Permission.WORKSPACE_READ
)


def _workspace_response(membership: Membership) -> WorkspaceResponse:
    """把成员关系转换为当前用户视角的 Workspace 响应。"""
    workspace = membership.workspace
    return WorkspaceResponse(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        status=workspace.status,
        role=Role(membership.role),
        created_at=workspace.created_at,
    )


@router.post(
    "",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create(
    payload: WorkspaceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    """创建 Workspace，并自动把当前用户设为 owner。"""
    try:
        membership = create_workspace(
            db,
            current_user,
            payload.name,
            payload.slug,
        )
    except WorkspaceSlugAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return _workspace_response(membership)


@router.get("", response_model=list[WorkspaceResponse])
def list_mine(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[WorkspaceResponse]:
    """只返回当前用户已经加入的 Workspace。"""
    memberships = list_workspaces_for_user(db, current_user.id)
    return [
        _workspace_response(membership)
        for membership in memberships
    ]


@router.get(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
)
def read_one(
    access: WorkspaceAccess = Depends(require_read_workspace),
) -> WorkspaceResponse:
    """返回当前用户所属的指定 Workspace。"""
    return _workspace_response(access.membership)


@router.post(
    "/{workspace_id}/members",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    payload: MemberCreate,
    access: WorkspaceAccess = Depends(require_manage_members),
    db: Session = Depends(get_db),
) -> MemberResponse:
    """由 owner 或 admin 添加已有用户到当前工作空间。"""
    try:
        membership = add_workspace_member(
            db,
            access.workspace.id,
            access.role,
            payload.email,
            payload.role,
        )
    except MemberRoleAssignmentError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ActiveUserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkspaceMemberAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return MemberResponse(
        user_id=membership.user_id,
        email=membership.user.email,
        role=Role(membership.role),
        joined_at=membership.created_at,
    )
