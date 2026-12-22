from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Credentials(BaseModel):
    """邮箱和密码的基础输入结构。"""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        local_part, separator, domain = email.partition("@")

        if not separator or not local_part or "." not in domain:
            raise ValueError("Invalid email address")

        return email


class RegisterRequest(Credentials):
    """注册请求。"""


class LoginRequest(Credentials):
    """登录请求。"""


class UserResponse(BaseModel):
    """返回给客户端的用户信息，不包含密码哈希。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    status: str
    created_at: datetime


class TokenResponse(BaseModel):
    """登录成功后的 JWT 响应。"""

    access_token: str
    token_type: str = "bearer"
