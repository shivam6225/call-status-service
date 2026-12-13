import logging
from pathlib import Path
import time

import psycopg

from call_status_service.config import Settings
from call_status_service.core import configure_logging

logger = logging.getLogger(__name__)

def _resolve_migrations_dir() -> Path:
    packaged = Path(__file__).resolve().parent / "migrations"
    if packaged.is_dir():
        return packaged
    return Path(__file__).resolve().parents[2] / "migrations"


DEFAULT_MIGRATIONS_DIR = _resolve_migrations_dir()


def apply_migrations(
    database_url: str,
    migrations_dir: Path = DEFAULT_MIGRATIONS_DIR,
    max_attempts: int = 10,
    retry_delay_seconds: float = 1.0,
) -> list[str]:
    """Apply pending SQL migrations idempotently and return newly applied filenames."""
    sql_files = sorted(migrations_dir.glob("*.sql"))
    if not sql_files:
        raise FileNotFoundError(f"No SQL migration files found in {migrations_dir}")
    conn = _connect_with_retry(database_url, max_attempts, retry_delay_seconds)
    applied_now: list[str] = []

    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        filename   TEXT PRIMARY KEY,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute("SELECT filename FROM schema_migrations")
                already_applied = {row[0] for row in cur.fetchall()}

                for sql_file in sql_files:
                    if sql_file.name in already_applied:
                        continue
                    cur.execute(sql_file.read_text(encoding="utf-8"))
                    cur.execute(
                        "INSERT INTO schema_migrations (filename) VALUES (%s)",
                        (sql_file.name,),
                    )
                    applied_now.append(sql_file.name)
                    logger.info("Applied migration %s", sql_file.name)
    finally:
        conn.close()

    if not applied_now:
        logger.info("Database schema is already up to date")
    return applied_now


def _connect_with_retry(
    database_url: str,
    max_attempts: int,
    retry_delay_seconds: float,
) -> psycopg.Connection:
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return psycopg.connect(database_url)
        except psycopg.OperationalError as exc:
            last_error = exc
            if attempt == max_attempts:
                break
            logger.warning(
                "Database connection attempt %d/%d failed; retrying in %.1fs",
                attempt,
                max_attempts,
                retry_delay_seconds,
            )
            time.sleep(retry_delay_seconds)
    assert last_error is not None
    raise last_error


if __name__ == "__main__":
    settings = Settings()
    configure_logging(settings.log_level, settings.log_file)
    apply_migrations(settings.database_url)
