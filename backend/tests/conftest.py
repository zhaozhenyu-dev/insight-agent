import os


os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://test:test@localhost:5432/insight_agent_test",
)
os.environ.setdefault(
    "JWT_SECRET",
    "test-jwt-secret-at-least-thirty-two-bytes-long",
)
