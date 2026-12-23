from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlsplit, urlunsplit


ROOT = Path(__file__).resolve().parents[1]
NGINX_CONFIG = Path("/etc/nginx/conf.d/default.conf")
BACKEND_URL = "http://127.0.0.1:8000"

NGINX_TEMPLATE = """
server {
    listen __PORT__;
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }

    location = /health {
        proxy_pass http://127.0.0.1:8000/health;
    }

    location = /ready {
        proxy_pass http://127.0.0.1:8000/ready;
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
""".strip()


def database_url(
    raw_url: str,
    *,
    username: str | None = None,
    password: str | None = None,
) -> str:
    """将 Render 连接串转换为 SQLAlchemy psycopg 格式。"""
    parsed = urlsplit(raw_url)
    scheme = parsed.scheme
    if scheme in {"postgres", "postgresql"}:
        scheme = "postgresql+psycopg"

    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    raw_user = username if username is not None else unquote(parsed.username or "")
    raw_secret = password if password is not None else unquote(parsed.password or "")
    user = quote_plus(raw_user)
    secret = quote_plus(raw_secret)
    netloc = f"{user}:{secret}@{host}{port}" if user else f"{host}{port}"
    return urlunsplit(
        (scheme, netloc, parsed.path or "/insight_agent", parsed.query, parsed.fragment)
    )


def prepare_database_environment() -> None:
    raw_database_url = os.environ["DATABASE_URL"]
    admin_url = database_url(raw_database_url)

    os.environ["DATABASE_URL"] = admin_url
    os.environ.setdefault(
        "APP_DATABASE_URL",
        database_url(
            raw_database_url,
            username="insight_agent_app",
            password=os.environ["APP_DATABASE_PASSWORD"],
        ),
    )
    os.environ.setdefault(
        "QUERY_DATABASE_URL",
        database_url(
            raw_database_url,
            username="insight_agent_readonly",
            password=os.environ["QUERY_DATABASE_PASSWORD"],
        ),
    )


def run_initialization() -> None:
    commands = [
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        [sys.executable, "scripts/setup_rls_role.py"],
        [sys.executable, "scripts/import_demo_data.py"],
        [sys.executable, "scripts/seed_catalog.py"],
        [sys.executable, "scripts/ensure_demo_user.py"],
        [sys.executable, "scripts/grant_demo_membership.py"],
    ]
    for command in commands:
        subprocess.run(command, cwd=ROOT, check=True)


def configure_nginx(port: str) -> None:
    NGINX_CONFIG.write_text(
        NGINX_TEMPLATE.replace("__PORT__", port),
        encoding="utf-8",
    )


def main() -> int:
    prepare_database_environment()
    run_initialization()
    configure_nginx(os.getenv("PORT", "10000"))

    backend = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=ROOT,
    )
    nginx = subprocess.Popen(
        ["nginx", "-g", "daemon off;"],
        cwd=ROOT,
    )

    def stop_processes(*_args: object) -> None:
        for process in (nginx, backend):
            if process.poll() is None:
                process.terminate()

    signal.signal(signal.SIGTERM, stop_processes)
    signal.signal(signal.SIGINT, stop_processes)

    try:
        while True:
            for process in (backend, nginx):
                return_code = process.poll()
                if return_code is not None:
                    stop_processes()
                    return return_code
            time.sleep(1)
    finally:
        stop_processes()
        for process in (nginx, backend):
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
