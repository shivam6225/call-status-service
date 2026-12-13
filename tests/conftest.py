import os
from collections.abc import AsyncIterator

import httpx
import psycopg
import pytest

from call_status_service.config import Settings
from call_status_service.main import create_app
from call_status_service.migrate import apply_migrations


def _get_test_database_url() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL",
        os.environ.get("DATABASE_URL", "postgresql://bolna:bolna@localhost:5432/call_status"),
    )


@pytest.fixture(scope="session")
def database_url() -> str:
    url = _get_test_database_url()
    try:
        with psycopg.connect(url, connect_timeout=2):
            pass
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL unavailable at {url}: {exc}")
    apply_migrations(url, max_attempts=1)
    return url


@pytest.fixture
def clean_tables(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE calls, call_events")
        conn.commit()


@pytest.fixture
async def client(database_url: str, clean_tables: None) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(
        Settings(database_url=database_url, pool_min_size=1, pool_max_size=10, log_file="")
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
