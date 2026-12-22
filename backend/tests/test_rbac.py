from app.core.rbac import (
    Permission,
    Role,
    can_assign_role,
    role_has_permission,
)


def test_all_roles_can_read_workspace():
    for role in Role:
        assert role_has_permission(
            role,
            Permission.WORKSPACE_READ,
        )


def test_only_owner_admin_and_analyst_can_run_analysis():
    assert role_has_permission(Role.OWNER, Permission.ANALYSIS_RUN)
    assert role_has_permission(Role.ADMIN, Permission.ANALYSIS_RUN)
    assert role_has_permission(Role.ANALYST, Permission.ANALYSIS_RUN)
    assert not role_has_permission(
        Role.VIEWER,
        Permission.ANALYSIS_RUN,
    )


def test_admin_cannot_assign_admin_or_owner():
    assert can_assign_role(Role.ADMIN, Role.ANALYST)
    assert can_assign_role(Role.ADMIN, Role.VIEWER)
    assert not can_assign_role(Role.ADMIN, Role.ADMIN)
    assert not can_assign_role(Role.ADMIN, Role.OWNER)


def test_owner_cannot_assign_another_owner():
    assert can_assign_role(Role.OWNER, Role.ADMIN)
    assert can_assign_role(Role.OWNER, Role.ANALYST)
    assert can_assign_role(Role.OWNER, Role.VIEWER)
    assert not can_assign_role(Role.OWNER, Role.OWNER)


def test_analyst_and_viewer_cannot_assign_roles():
    for role in (Role.ANALYST, Role.VIEWER):
        for target_role in Role:
            assert not can_assign_role(role, target_role)
