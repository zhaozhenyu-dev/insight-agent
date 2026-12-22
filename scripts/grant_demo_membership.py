from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.rbac import Role  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.identity import (  # noqa: E402
    Membership,
    User,
    Workspace,
)


def main() -> None:
    """幂等授予演示用户一个本地合成数据工作空间角色。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--email",
        default="demo-user-1@example.com",
    )
    parser.add_argument(
        "--workspace",
        default="tenant-a",
    )
    parser.add_argument(
        "--role",
        choices=[role.value for role in Role],
        default=Role.ANALYST.value,
    )
    args = parser.parse_args()

    with SessionLocal() as session:
        user = session.scalar(
            select(User).where(User.email == args.email.lower())
        )
        workspace = session.scalar(
            select(Workspace).where(
                Workspace.slug == args.workspace
            )
        )
        if user is None:
            raise RuntimeError(f"User not found: {args.email}")
        if workspace is None:
            raise RuntimeError(
                f"Workspace not found: {args.workspace}"
            )

        membership = session.scalar(
            select(Membership).where(
                Membership.user_id == user.id,
                Membership.workspace_id == workspace.id,
            )
        )
        if membership is None:
            membership = Membership(
                user_id=user.id,
                workspace_id=workspace.id,
                role=args.role,
            )
            session.add(membership)
        else:
            membership.role = args.role

        session.commit()

        print(f"email={user.email}")
        print(f"workspace={workspace.slug}")
        print(f"role={membership.role}")


if __name__ == "__main__":
    main()
