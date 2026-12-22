from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """项目统一配置。"""

    app_name: str = "InsightAgent"
    app_version: str = "0.1.0"
    environment: str = "development"

    database_url: str
    app_database_url: str | None = None
    query_database_url: str | None = None
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


def get_settings() -> Settings:
    """创建并返回项目配置对象。"""
    return Settings()
