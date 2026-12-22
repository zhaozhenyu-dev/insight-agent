from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """用户在一个工作空间中的角色。"""

    OWNER = "owner"
    ADMIN = "admin"
    ANALYST = "analyst"
    VIEWER = "viewer"


class Permission(StrEnum):
    """工作空间内可执行的操作。"""

    WORKSPACE_READ = "workspace:read"
    WORKSPACE_MANAGE = "workspace:manage"
    MEMBERS_MANAGE = "members:manage"
    ANALYSIS_RUN = "analysis:run"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: frozenset(
        {
            Permission.WORKSPACE_READ,
            Permission.WORKSPACE_MANAGE,
            Permission.MEMBERS_MANAGE,
            Permission.ANALYSIS_RUN,
        }
    ),
    Role.ADMIN: frozenset(
        {
            Permission.WORKSPACE_READ,
            Permission.MEMBERS_MANAGE,
            Permission.ANALYSIS_RUN,
        }
    ),
    Role.ANALYST: frozenset(
        {
            Permission.WORKSPACE_READ,
            Permission.ANALYSIS_RUN,
        }
    ),
    Role.VIEWER: frozenset(
        {
            Permission.WORKSPACE_READ,
        }
    ),
}


ASSIGNABLE_ROLES: dict[Role, frozenset[Role]] = {
    Role.OWNER: frozenset(
        {
            Role.ADMIN,
            Role.ANALYST,
            Role.VIEWER,
        }
    ),
    Role.ADMIN: frozenset(
        {
            Role.ANALYST,
            Role.VIEWER,
        }
    ),
    Role.ANALYST: frozenset(),
    Role.VIEWER: frozenset(),
}


def role_has_permission(role: Role, permission: Permission) -> bool:
    """判断角色是否拥有指定权限。"""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def can_assign_role(actor_role: Role, target_role: Role) -> bool:
    """判断当前角色能否为成员分配目标角色。"""
    return target_role in ASSIGNABLE_ROLES.get(actor_role, frozenset())
