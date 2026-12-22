from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


settings = get_settings()

# 管理员数据库引擎：用于迁移、种子脚本和数据维护。
admin_engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
)

# 管理员 Session 工厂：脚本可以访问全部工作空间。
SessionLocal = sessionmaker(
    bind=admin_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)

# API 运行时数据库引擎：普通应用角色，受 PostgreSQL RLS 约束。
app_engine = create_engine(
    settings.app_database_url or settings.database_url,
    pool_pre_ping=True,
)

# API Session 工厂：每个受保护请求都会设置当前工作空间上下文。
AppSessionLocal = sessionmaker(
    bind=app_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)

# 只读查询引擎：只允许执行已通过安全校验的 SELECT。
query_engine = create_engine(
    settings.query_database_url
    or settings.app_database_url
    or settings.database_url,
    pool_pre_ping=True,
)

QuerySessionLocal = sessionmaker(
    bind=query_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """为每个 API 请求创建一个运行时 Session。"""
    db = AppSessionLocal()

    try:
        yield db
    finally:
        db.close()


def get_query_db() -> Generator[Session, None, None]:
    """为只读查询创建一个独立数据库会话。"""
    db = QuerySessionLocal()

    try:
        yield db
    finally:
        db.close()


def check_database_health() -> bool:
    """使用 API 运行时账号检查 PostgreSQL 是否可连接。"""
    try:
        with app_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False
