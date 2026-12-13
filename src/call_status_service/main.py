from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
import logging
import time

from fastapi import FastAPI, Request, Response

from call_status_service.config import Settings
from call_status_service.core import configure_logging, create_pool
from call_status_service.routers import api_router

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or Settings()
    configure_logging(cfg.log_level, cfg.log_file)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("Opening PostgreSQL connection pool")
        pool = create_pool(
            database_url=cfg.database_url,
            min_size=cfg.pool_min_size,
            max_size=cfg.pool_max_size,
        )
        await pool.open()
        app.state.pool = pool
        try:
            yield
        finally:
            logger.info("Closing PostgreSQL connection pool")
            await pool.close()

    app = FastAPI(
        title="Call Status Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def log_requests(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "HTTP %s %s status=%d duration_ms=%.2f",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response

    app.include_router(api_router)
    return app


app = create_app()
