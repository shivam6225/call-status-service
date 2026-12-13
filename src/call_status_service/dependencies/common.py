from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from call_status_service.services import CallRepository, CallService


def get_db_pool(request: Request) -> AsyncConnectionPool:
    """Return the shared PostgreSQL connection pool from application state."""
    return request.app.state.pool


async def get_db_conn(
    pool: Annotated[AsyncConnectionPool, Depends(get_db_pool)],
) -> AsyncIterator[AsyncConnection[Any]]:
    """Yield a connection from the shared pool for the lifetime of the request."""
    async with pool.connection() as conn:
        yield conn


def get_call_service() -> CallService:
    """Provide a CallService backed by CallRepository."""
    return CallService(repository=CallRepository())


def _require_non_blank_path(value: str, name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{name} must not be blank",
        )
    return stripped


def valid_provider(provider: str) -> str:
    """Validate and normalize the {provider} path parameter."""
    return _require_non_blank_path(provider, "provider")


def valid_call_id(call_id: str) -> str:
    """Validate and normalize the {call_id} path parameter."""
    return _require_non_blank_path(call_id, "call_id")


DbPoolDep = Annotated[AsyncConnectionPool, Depends(get_db_pool)]
DbConnDep = Annotated[AsyncConnection[Any], Depends(get_db_conn)]
CallServiceDep = Annotated[CallService, Depends(get_call_service)]
ValidProvider = Annotated[str, Depends(valid_provider)]
ValidCallId = Annotated[str, Depends(valid_call_id)]
