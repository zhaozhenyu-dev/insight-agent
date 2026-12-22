from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.core.rbac import Role


SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class WorkspaceCreate(BaseModel):
    """创建 Workspace 的请求。"""

    name: str = Field(min_length=2, max_length=128)
    slug: str = Field(min_length=2, max_length=128)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 2:
            raise ValueError("Workspace name is too short")
        return normalized

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not SLUG_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Slug may contain lowercase letters, numbers, and hyphens"
            )
        return normalized


class MemberCreate(BaseModel):
    """添加工作空间成员的请求。"""

    email: str = Field(min_length=3, max_length=255)
    role: Role = Role.VIEWER

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        local_part, separator, domain = email.partition("@")

        if not separator or not local_part or "." not in domain:
            raise ValueError("Invalid email address")

        return email


class WorkspaceResponse(BaseModel):
    """返回给当前用户的 Workspace 信息。"""

    id: int
    name: str
    slug: str
    status: str
    role: Role
    created_at: datetime


class MemberResponse(BaseModel):
    """新增成功的成员信息。"""

    user_id: int
    email: str
    role: Role
    joined_at: datetime
