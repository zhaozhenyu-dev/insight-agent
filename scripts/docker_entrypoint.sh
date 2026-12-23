#!/usr/bin/env bash
set -euo pipefail

python -m alembic upgrade head
python scripts/setup_rls_role.py
python scripts/import_demo_data.py
python scripts/seed_catalog.py
python scripts/ensure_demo_user.py
python scripts/grant_demo_membership.py

exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
