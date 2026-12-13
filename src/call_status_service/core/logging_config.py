import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys


def configure_logging(
    level: str = "INFO",
    log_file: str | None = "logs/app.log",
) -> None:
    """Configure stdout and rotating file logging without duplicating handlers."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )

    app_logger = logging.getLogger("call_status_service")
    app_logger.setLevel(numeric_level)
    app_logger.propagate = False
    app_logger.handlers.clear()

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    app_logger.addHandler(stream_handler)

    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=5_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        app_logger.addHandler(file_handler)
