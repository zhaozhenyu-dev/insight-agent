from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class DataSource(Base):
    """一个工作空间可访问的数据源。"""

    __tablename__ = "data_sources"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128))
    database_schema: Mapped[str] = mapped_column(
        String(64),
        default="public",
        server_default="public",
    )
    readonly_role: Mapped[str] = mapped_column(
        String(128),
        default="",
        server_default="",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default="active",
        server_default="active",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    tables: Mapped[list["CatalogTable"]] = relationship(
        back_populates="data_source",
        cascade="all, delete-orphan",
    )


class CatalogTable(Base):
    """数据目录中的表及其业务说明。"""

    __tablename__ = "catalog_tables"
    __table_args__ = (
        UniqueConstraint(
            "data_source_id",
            "schema_name",
            "table_name",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    data_source_id: Mapped[int] = mapped_column(
        ForeignKey("data_sources.id", ondelete="CASCADE"),
        index=True,
    )
    schema_name: Mapped[str] = mapped_column(String(64))
    table_name: Mapped[str] = mapped_column(String(128), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    data_source: Mapped["DataSource"] = relationship(
        back_populates="tables",
    )
    columns: Mapped[list["CatalogColumn"]] = relationship(
        back_populates="table",
        cascade="all, delete-orphan",
        order_by="CatalogColumn.ordinal_position",
    )


class CatalogColumn(Base):
    """表目录中的字段及其业务说明。"""

    __tablename__ = "catalog_columns"
    __table_args__ = (
        UniqueConstraint("table_id", "column_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(
        ForeignKey("catalog_tables.id", ondelete="CASCADE"),
        index=True,
    )
    column_name: Mapped[str] = mapped_column(String(128))
    data_type: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    is_sensitive: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    ordinal_position: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )

    table: Mapped["CatalogTable"] = relationship(
        back_populates="columns",
    )


class Metric(Base):
    """一个工作空间内的业务指标口径。"""

    __tablename__ = "metrics"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
    )
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128), index=True)
    aliases: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
    )
    description: Mapped[str] = mapped_column(Text, default="")
    expression: Mapped[str] = mapped_column(Text)
    source_tables: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
    )
    source_columns: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
    )
    unit: Mapped[str] = mapped_column(String(32), default="")
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default="1",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
