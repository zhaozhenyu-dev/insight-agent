from __future__ import annotations

import csv
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.session import SessionLocal  # noqa: E402
from app.models.business import (  # noqa: E402
    Customer,
    Order,
    OrderItem,
    Refund,
    Region,
)
from app.models.identity import Workspace  # noqa: E402


DATA_DIR = ROOT / "data" / "demo"
MONEY_QUANT = Decimal("0.01")


def load_csv(filename: str) -> list[dict[str, str]]:
    """读取 data/demo 文件夹中的一个 CSV 文件。"""
    path = DATA_DIR / filename

    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def parse_datetime(value: str) -> datetime | None:
    """把 CSV 中的 ISO 时间字符串转为带 UTC 的 datetime。"""
    if not value:
        return None

    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)

    return parsed


def parse_money(value: str) -> Decimal:
    """把金额转为保留两位小数的 Decimal。"""
    return Decimal(value).quantize(MONEY_QUANT)


def upsert(
    session: Session,
    model: type[Any],
    lookup: dict[str, Any],
    values: dict[str, Any],
) -> Any:
    """根据唯一业务字段新增或更新一条记录。"""
    instance = session.scalar(select(model).filter_by(**lookup))

    if instance is None:
        instance = model(**lookup, **values)
        session.add(instance)
    else:
        for key, value in values.items():
            setattr(instance, key, value)

    session.flush()
    return instance


def import_identity_data(
    session: Session,
    tenants: list[dict[str, str]],
) -> dict[str, Workspace]:
    """把 CSV 中的租户映射为数据库中的 Workspace。"""
    workspaces: dict[str, Workspace] = {}

    for row in tenants:
        slug = row["tenant_id"]

        workspaces[slug] = upsert(
            session,
            Workspace,
            {"slug": slug},
            {
                "name": row["tenant_name"],
                "status": "active",
            },
        )

    return workspaces


def import_business_data(session: Session) -> None:
    """按照外键依赖顺序导入全部业务数据。"""
    tenants = load_csv("tenants.csv")
    regions = load_csv("regions.csv")
    customers = load_csv("customers.csv")
    orders = load_csv("orders.csv")
    order_items = load_csv("order_items.csv")
    refunds = load_csv("refunds.csv")

    workspaces = import_identity_data(session, tenants)

    region_models: dict[tuple[str, str], Region] = {}
    for row in regions:
        tenant_id = row["tenant_id"]
        workspace = workspaces[tenant_id]

        region = upsert(
            session,
            Region,
            {
                "workspace_id": workspace.id,
                "region_code": row["region_id"],
            },
            {"name": row["region_name"]},
        )
        region_models[(tenant_id, row["region_id"])] = region

    customer_models: dict[tuple[str, str], Customer] = {}
    for row in customers:
        tenant_id = row["tenant_id"]
        workspace = workspaces[tenant_id]
        region = region_models[(tenant_id, row["region_id"])]

        customer = upsert(
            session,
            Customer,
            {
                "workspace_id": workspace.id,
                "customer_code": row["customer_id"],
            },
            {
                "region_id": region.id,
                "customer_name": row["customer_name"],
                "province": row["province"],
            },
        )
        customer_models[(tenant_id, row["customer_id"])] = customer

    order_models: dict[tuple[str, str], Order] = {}
    for row in orders:
        tenant_id = row["tenant_id"]
        workspace = workspaces[tenant_id]
        customer = customer_models[(tenant_id, row["customer_id"])]
        region = region_models[(tenant_id, row["region_id"])]

        order = upsert(
            session,
            Order,
            {
                "workspace_id": workspace.id,
                "order_code": row["order_id"],
            },
            {
                "customer_id": customer.id,
                "region_id": region.id,
                "order_amount": parse_money(row["order_amount"]),
                "paid_amount": parse_money(row["paid_amount"]),
                "status": row["status"],
                "created_at": parse_datetime(row["created_at"]),
                "paid_at": parse_datetime(row["paid_at"]),
            },
        )
        order_models[(tenant_id, row["order_id"])] = order

    for row in order_items:
        tenant_id = row["tenant_id"]
        workspace = workspaces[tenant_id]
        order = order_models[(tenant_id, row["order_id"])]

        upsert(
            session,
            OrderItem,
            {
                "workspace_id": workspace.id,
                "item_code": row["item_id"],
            },
            {
                "order_id": order.id,
                "category": row["category"],
                "product_name": row["product_name"],
                "quantity": int(row["quantity"]),
                "unit_price": parse_money(row["unit_price"]),
                "line_amount": parse_money(row["line_amount"]),
            },
        )

    for row in refunds:
        tenant_id = row["tenant_id"]
        workspace = workspaces[tenant_id]
        order = order_models[(tenant_id, row["order_id"])]

        upsert(
            session,
            Refund,
            {
                "workspace_id": workspace.id,
                "refund_code": row["refund_id"],
            },
            {
                "order_id": order.id,
                "refund_amount": parse_money(row["refund_amount"]),
                "refund_reason": row["refund_reason"],
                "refunded_at": parse_datetime(row["refunded_at"]),
            },
        )


def main() -> None:
    """在一个事务中导入数据，失败时整体回滚。"""
    try:
        with SessionLocal() as session:
            import_business_data(session)
            session.commit()

            models = [
                Workspace,
                Region,
                Customer,
                Order,
                OrderItem,
                Refund,
            ]

            for model in models:
                count = session.scalar(
                    select(func.count()).select_from(model)
                )
                print(f"{model.__tablename__}={count}")

    except SQLAlchemyError:
        raise


if __name__ == "__main__":
    main()