import logging

from psycopg_pool import AsyncConnectionPool

logger = logging.getLogger(__name__)


def create_pool(database_url: str, min_size: int = 2, max_size: int = 10) -> AsyncConnectionPool:
    """Create an async PostgreSQL connection pool (opened explicitly in app lifespan)."""
    return AsyncConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        open=False,
    )


async def check_db_health(pool: AsyncConnectionPool) -> bool:
    """Verify database connectivity with a lightweight query."""
    try:
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1")
                row = await cur.fetchone()
                return row is not None and row[0] == 1
    except Exception:
        logger.warning("Database health check failed", exc_info=True)
        return False
