from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.models.identity import User


class AuthServiceError(Exception):
    """认证业务错误基类。"""


class EmailAlreadyRegisteredError(AuthServiceError):
    """邮箱已被注册。"""


class InvalidCredentialsError(AuthServiceError):
    """邮箱、密码或账号状态无效。"""


def normalize_email(email: str) -> str:
    """统一邮箱格式，避免大小写和空格产生重复账号。"""
    return email.strip().lower()


def get_user_by_email(
    session: Session,
    email: str,
) -> User | None:
    """按规范化邮箱查询用户。"""
    normalized_email = normalize_email(email)
    statement = select(User).where(User.email == normalized_email)
    return session.scalar(statement)


def register_user(
    session: Session,
    email: str,
    password: str,
) -> User:
    """创建新用户并保存密码哈希。"""
    normalized_email = normalize_email(email)

    if get_user_by_email(session, normalized_email) is not None:
        raise EmailAlreadyRegisteredError("Email is already registered")

    user = User(
        email=normalized_email,
        password_hash=hash_password(password),
        status="active",
    )
    session.add(user)

    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise EmailAlreadyRegisteredError(
            "Email is already registered"
        ) from exc

    session.refresh(user)
    return user


def authenticate_user(
    session: Session,
    email: str,
    password: str,
) -> User:
    """验证邮箱、密码和账号状态。"""
    user = get_user_by_email(session, email)
    password_valid = bool(
        user is not None
        and verify_password(password, user.password_hash)
    )

    if not password_valid or user.status != "active":
        raise InvalidCredentialsError("Invalid email or password")

    return user


def issue_access_token(user: User) -> str:
    """为认证通过的用户签发 JWT。"""
    return create_access_token(user.id)
