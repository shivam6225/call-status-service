from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables."""

    database_url: str = "postgresql://bolna:bolna@localhost:5432/call_status"
    pool_min_size: int = 2
    pool_max_size: int = 10
    log_level: str = "INFO"
    log_file: str = "logs/app.log"

    model_config = SettingsConfigDict(env_prefix="", extra="ignore")
