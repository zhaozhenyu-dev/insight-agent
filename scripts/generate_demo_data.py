from __future__ import annotations

import csv
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

# 项目根目录和输出目录
ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "data" / "demo"

# 固定日期和随机种子，保证每次生成结果一致
START_DATE = date(2026, 7, 1)
END_DATE = date(2026, 12, 20)
RANDOM_SEED = 42

# 两个模拟租户
TENANTS = [
    ("tenant-a", "甲公司"),
    ("tenant-b", "乙公司"),
]

# 两个大区和对应省份
REGION_DEFS = [
    ("华东", ["上海", "江苏", "浙江", "安徽"]),
    ("华北", ["北京", "天津", "河北", "山西"]),
]

# 商品类别和可能的单价
PRODUCT_PRICES = {
    "美妆个护": [59, 89, 129, 199],
    "数码配件": [39, 79, 129, 259],
    "家居日用": [29, 49, 89, 159],
    "服饰鞋包": [99, 149, 229, 399],
    "食品饮料": [19, 29, 49, 79],
}

REFUND_REASONS = [
    "商品质量问题",
    "物流延误",
    "商品与描述不符",
    "客户取消购买",
    "尺码或型号不合适",
]


def write_table(path: Path, rows: list[dict]) -> None:
    """把一组字典写入 CSV 文件。"""
    if not rows:
        return

    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys()),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def generate_tables() -> dict[str, list[dict]]:
    """按照固定规则生成全部模拟数据。"""
    rng = random.Random(RANDOM_SEED)

    tenants: list[dict] = []
    regions: list[dict] = []
    customers: list[dict] = []
    orders: list[dict] = []
    order_items: list[dict] = []
    refunds: list[dict] = []

    # 生成租户、地区、客户
    for tenant_index, (tenant_id, tenant_name) in enumerate(
        TENANTS,
        start=1,
    ):
        tenants.append(
            {
                "tenant_id": tenant_id,
                "tenant_name": tenant_name,
            }
        )

        for region_index, (region_name, provinces) in enumerate(
            REGION_DEFS,
            start=1,
        ):
            region_id = f"{tenant_id}-R{region_index}"
            regions.append(
                {
                    "region_id": region_id,
                    "tenant_id": tenant_id,
                    "region_name": region_name,
                }
            )

            for province_index, province in enumerate(
                provinces,
                start=1,
            ):
                customer_id = (
                    f"{tenant_id}-C{region_index}{province_index:02d}"
                )
                customers.append(
                    {
                        "customer_id": customer_id,
                        "tenant_id": tenant_id,
                        "region_id": region_id,
                        "customer_name": (
                            f"模拟客户{tenant_index}"
                            f"{region_index}{province_index:02d}"
                        ),
                        "province": province,
                    }
                )

    order_counter = 0
    item_counter = 0
    refund_counter = 0

    current_date = START_DATE

    while current_date <= END_DATE:
        for tenant_id, _ in TENANTS:
            tenant_customers = [
                customer
                for customer in customers
                if customer["tenant_id"] == tenant_id
            ]

            # 每个租户每天随机生成 1 到 3 个订单
            daily_order_count = rng.randint(1, 3)

            for _ in range(daily_order_count):
                order_counter += 1
                order_id = f"{tenant_id}-O{order_counter:06d}"

                customer = rng.choice(tenant_customers)

                status = rng.choices(
                    ["paid", "unpaid", "cancelled"],
                    weights=[80, 15, 5],
                    k=1,
                )[0]

                created_at = datetime.combine(
                    current_date,
                    time(9, 0),
                ) + timedelta(minutes=rng.randint(0, 540))

                paid_at = ""
                if status == "paid":
                    paid_at = (
                        created_at + timedelta(minutes=rng.randint(1, 30))
                    ).isoformat(timespec="seconds")

                item_rows: list[dict] = []
                item_count = rng.randint(1, 2)

                for _ in range(item_count):
                    item_counter += 1

                    category = rng.choice(list(PRODUCT_PRICES.keys()))
                    unit_price = rng.choice(PRODUCT_PRICES[category])
                    quantity = rng.randint(1, 4)

                    item_rows.append(
                        {
                            "item_id": f"{tenant_id}-I{item_counter:07d}",
                            "order_id": order_id,
                            "tenant_id": tenant_id,
                            "category": category,
                            "product_name": (
                                f"{category}-模拟商品{item_counter:04d}"
                            ),
                            "quantity": quantity,
                            "unit_price": unit_price,
                            "line_amount": unit_price * quantity,
                        }
                    )

                order_amount = sum(
                    item["line_amount"] for item in item_rows
                )
                paid_amount = order_amount if status == "paid" else 0

                orders.append(
                    {
                        "order_id": order_id,
                        "tenant_id": tenant_id,
                        "customer_id": customer["customer_id"],
                        "region_id": customer["region_id"],
                        "order_amount": order_amount,
                        "paid_amount": paid_amount,
                        "status": status,
                        "created_at": created_at.isoformat(
                            timespec="seconds"
                        ),
                        "paid_at": paid_at,
                    }
                )
                order_items.extend(item_rows)

                # 只有已支付且距离结束日期至少 7 天的订单才可能退款
                can_refund = (
                    status == "paid"
                    and current_date <= END_DATE - timedelta(days=7)
                )

                if can_refund and rng.random() < 0.08:
                    refund_counter += 1
                    is_full_refund = rng.choice([True, False])

                    refund_amount = (
                        order_amount
                        if is_full_refund
                        else max(1, order_amount // 2)
                    )

                    refunded_at = (
                        created_at
                        + timedelta(days=rng.randint(1, 7))
                    ).isoformat(timespec="seconds")

                    refunds.append(
                        {
                            "refund_id": (
                                f"{tenant_id}-F{refund_counter:06d}"
                            ),
                            "order_id": order_id,
                            "tenant_id": tenant_id,
                            "refund_amount": refund_amount,
                            "refund_reason": rng.choice(REFUND_REASONS),
                            "refunded_at": refunded_at,
                        }
                    )

        current_date += timedelta(days=1)

    return {
        "tenants.csv": tenants,
        "regions.csv": regions,
        "customers.csv": customers,
        "orders.csv": orders,
        "order_items.csv": order_items,
        "refunds.csv": refunds,
    }


def main() -> None:
    """生成全部数据并写入 data/demo 目录。"""
    tables = generate_tables()

    for filename, rows in tables.items():
        write_table(OUTPUT_DIR / filename, rows)

    print(f"output={OUTPUT_DIR}")
    print(f"tenants={len(tables['tenants.csv'])}")
    print(f"regions={len(tables['regions.csv'])}")
    print(f"customers={len(tables['customers.csv'])}")
    print(f"orders={len(tables['orders.csv'])}")
    print(f"order_items={len(tables['order_items.csv'])}")
    print(f"refunds={len(tables['refunds.csv'])}")


if __name__ == "__main__":
    main()