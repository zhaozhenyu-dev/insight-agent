from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.identity import User  # noqa: E402


def main() -> None:
    """为本地 Compose 演示幂等创建可登录账号。"""
    email = os.getenv(
        "DEMO_USER_EMAIL",
        "demo-user-1@example.com",
    ).strip().lower()
    password = os.getenv(
        "DEMO_USER_PASSWORD",
        "DemoPass123!",
    )
    if len(password) < 8:
        raise RuntimeError("DEMO_USER_PASSWORD must be at least 8 characters")

    with SessionLocal() as session:
        user = session.scalar(
            select(User).where(User.email == email)
        )
        if user is None:
            user = User(
                email=email,
                password_hash=hash_password(password),
                status="active",
            )
            session.add(user)
        else:
            user.password_hash = hash_password(password)
            user.status = "active"
        session.commit()

        print(f"demo_user={user.email}")
        print(f"demo_user_status={user.status}")


if __name__ == "__main__":
    main()
