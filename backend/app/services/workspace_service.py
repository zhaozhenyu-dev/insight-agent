from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.rbac import Role, can_assign_role
from app.models.identity import Membership, User, Workspace


class WorkspaceServiceError(Exception):
    """工作空间业务错误基类。"""


class WorkspaceSlugAlreadyExistsError(WorkspaceServiceError):
    """Workspace 的 slug 已被使用。"""


class WorkspaceMemberAlreadyExistsError(WorkspaceServiceError):
    """用户已经是该工作空间的成员。"""


class ActiveUserNotFoundError(WorkspaceServiceError):
    """待添加的用户不存在或不可用。"""


class MemberRoleAssignmentError(WorkspaceServiceError):
    """当前角色无权分配目标角色。"""


def get_workspace_by_slug(
    session: Session,
    slug: str,
) -> Workspace | None:
    """按唯一 slug 查询 Workspace。"""
    statement = select(Workspace).where(Workspace.slug == slug)
    return session.scalar(statement)


def create_workspace(
    session: Session,
    user: User,
    name: str,
    slug: str,
) -> Membership:
    """创建 Workspace，并在同一事务中把创建者设为 owner。"""
    if get_workspace_by_slug(session, slug) is not None:
        raise WorkspaceSlugAlreadyExistsError(
            "Workspace slug is already registered"
        )

    workspace = Workspace(
        name=name,
        slug=slug,
        status="active",
    )

    try:
        session.add(workspace)
        session.flush()

        membership = Membership(
            user_id=user.id,
            workspace_id=workspace.id,
            role=Role.OWNER.value,
        )
        session.add(membership)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise WorkspaceSlugAlreadyExistsError(
            "Workspace slug is already registered"
        ) from exc

    session.refresh(workspace)
    session.refresh(membership)
    membership.workspace = workspace
    membership.user = user
    return membership


def list_workspaces_for_user(
    session: Session,
    user_id: int,
) -> list[Membership]:
    """只返回当前用户已加入且处于启用状态的 Workspace。"""
    statement = (
        select(Membership)
        .join(Membership.workspace)
        .options(joinedload(Membership.workspace))
        .where(
            Membership.user_id == user_id,
            Workspace.status == "active",
        )
        .order_by(Membership.created_at, Membership.id)
    )
    return list(session.scalars(statement).all())


def get_workspace_membership(
    session: Session,
    user_id: int,
    workspace_id: int,
) -> Membership | None:
    """查询用户在工作空间中的成员关系。"""
    statement = (
        select(Membership)
        .options(joinedload(Membership.workspace))
        .where(
            Membership.user_id == user_id,
            Membership.workspace_id == workspace_id,
        )
    )
    return session.scalar(statement)


def add_workspace_member(
    session: Session,
    workspace_id: int,
    actor_role: Role,
    email: str,
    target_role: Role,
) -> Membership:
    """添加已有用户，并检查当前角色是否有权分配目标角色。"""
    if not can_assign_role(actor_role, target_role):
        raise MemberRoleAssignmentError(
            "Current role cannot assign the requested role"
        )

    normalized_email = email.strip().lower()
    user = session.scalar(
        select(User).where(User.email == normalized_email)
    )
    if user is None or user.status != "active":
        raise ActiveUserNotFoundError("Active user not found")

    existing_membership = session.scalar(
        select(Membership.id).where(
            Membership.user_id == user.id,
            Membership.workspace_id == workspace_id,
        )
    )
    if existing_membership is not None:
        raise WorkspaceMemberAlreadyExistsError(
            "User is already a workspace member"
        )

    membership = Membership(
        user_id=user.id,
        workspace_id=workspace_id,
        role=target_role.value,
    )
    session.add(membership)

    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise WorkspaceMemberAlreadyExistsError(
            "User is already a workspace member"
        ) from exc

    session.refresh(membership)
    membership.user = user
    return membership
