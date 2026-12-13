from pydantic import BaseModel


class HealthOut(BaseModel):
    """Service health response."""

    status: str
