from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.session import SessionLocal  # noqa: E402
from app.models.catalog import (  # noqa: E402
    CatalogColumn,
    CatalogTable,
    DataSource,
    Metric,
)
from app.models.identity import Workspace  # noqa: E402
from app.services.catalog_seed_service import (  # noqa: E402
    seed_workspace_catalog,
)


CATALOG_DIR = ROOT / "data" / "catalog"


def load_json(filename: str) -> Any:
    """读取 data/catalog 下的 JSON 文件。"""
    path = CATALOG_DIR / filename
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def main() -> None:
    """为每个启用的工作空间幂等写入业务表和指标目录。"""
    business_catalog = load_json("business_catalog.json")
    metrics = load_json("metrics.json")

    try:
        with SessionLocal() as session:
            workspaces = list(
                session.scalars(
                    select(Workspace)
                    .where(Workspace.status == "active")
                    .order_by(Workspace.id)
                ).all()
            )

            for workspace in workspaces:
                seed_workspace_catalog(
                    session,
                    workspace.id,
                    business_catalog,
                    metrics,
                )

            session.commit()

            models = [
                DataSource,
                CatalogTable,
                CatalogColumn,
                Metric,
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
