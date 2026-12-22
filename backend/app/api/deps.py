from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.core.rbac import Permission, Role, role_has_permission
from app.db.rls import set_workspace_context
from app.db.session import get_db
from app.models.identity import Membership, User, Workspace
from app.services.workspace_service import get_workspace_membership


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    db: Session = Depends(get_db),
) -> User:
    """从 Authorization（授权请求头）读取 JWT 并返回当前用户。"""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    subject = payload.get("sub")
    try:
        user_id = int(subject)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.get(User, user_id)
    if user is None or user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User is unavailable",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


@dataclass(frozen=True)
class WorkspaceAccess:
    """当前用户对某个工作空间的有效访问上下文。"""

    workspace: Workspace
    membership: Membership
    role: Role


def get_workspace_access(
    workspace_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceAccess:
    """确认用户属于工作空间；非成员统一返回 404。"""
    membership = get_workspace_membership(
        db,
        current_user.id,
        workspace_id,
    )
    if (
        membership is None
        or membership.workspace.status != "active"
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )

    try:
        role = Role(membership.role)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient workspace permissions",
        ) from exc

    set_workspace_context(db, membership.workspace.id)

    return WorkspaceAccess(
        workspace=membership.workspace,
        membership=membership,
        role=role,
    )


def require_workspace_permission(permission: Permission):
    """生成检查工作空间权限的 FastAPI 依赖。"""

    def dependency(
        access: WorkspaceAccess = Depends(get_workspace_access),
    ) -> WorkspaceAccess:
        if not role_has_permission(access.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient workspace permissions",
            )
        return access

    return dependency
