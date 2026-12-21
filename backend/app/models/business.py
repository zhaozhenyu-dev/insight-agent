from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Region(Base):
    """地区表。"""

    __tablename__ = "regions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "region_code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
    )
    region_code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))


class Customer(Base):
    """客户表。"""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("workspace_id", "customer_code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
    )
    region_id: Mapped[int] = mapped_column(
        ForeignKey("regions.id"),
        index=True,
    )
    customer_code: Mapped[str] = mapped_column(String(64))
    customer_name: Mapped[str] = mapped_column(String(128))
    province: Mapped[str] = mapped_column(String(64))


class Order(Base):
    """订单表，同时保留下单金额和支付金额。"""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("workspace_id", "order_code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"),
        index=True,
    )
    region_id: Mapped[int] = mapped_column(
        ForeignKey("regions.id"),
        index=True,
    )
    order_code: Mapped[str] = mapped_column(String(64))
    order_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    status: Mapped[str] = mapped_column(
        String(32),
        index=True,
        default="unpaid",
        server_default="unpaid",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
    )
    refunds: Mapped[list["Refund"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
    )


class OrderItem(Base):
    """订单明细表。"""

    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("workspace_id", "item_code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
    )
    item_code: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(64))
    product_name: Mapped[str] = mapped_column(String(128))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    line_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    order: Mapped["Order"] = relationship(
        back_populates="items",
    )


class Refund(Base):
    """退款表。"""

    __tablename__ = "refunds"
    __table_args__ = (
        UniqueConstraint("workspace_id", "refund_code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
    )
    refund_code: Mapped[str] = mapped_column(String(64))
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    refund_reason: Mapped[str] = mapped_column(String(255))
    refunded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )

    order: Mapped["Order"] = relationship(
        back_populates="refunds",
    )