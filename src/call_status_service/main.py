from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI

from call_status_service.config import Settings
from call_status_service.db import create_pool
from call_status_service.routers import api_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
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
            await pool.close()

    app = FastAPI(
        title="Call Status Service",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(api_router)
    return app


app = create_app()
