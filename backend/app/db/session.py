from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


settings = get_settings()

# 数据库引擎：负责管理连接池和实际数据库连接
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
)

# Session 工厂：负责创建数据库会话
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """为每个请求创建一个 Session，并在请求结束后关闭。"""
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()