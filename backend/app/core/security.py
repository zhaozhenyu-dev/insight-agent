from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError

from app.core.config import get_settings


password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """把明文密码转换为不可逆的安全哈希。"""
    return password_hasher.hash(password)


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """检查明文密码是否与数据库中的密码哈希匹配。"""
    try:
        return password_hasher.verify(plain_password, stored_hash)
    except PwdlibError:
        return False


def create_access_token(
    user_id: int,
    expires_minutes: int | None = None,
) -> str:
    """为用户签发带过期时间的 JWT（JSON Web Token，登录凭证）。"""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    minutes = expires_minutes or settings.access_token_expire_minutes

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }

    return jwt.encode(
        payload,
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict[str, Any]:
    """验证 JWT 的签名与有效期，并返回载荷。"""
    settings = get_settings()

    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
    )
