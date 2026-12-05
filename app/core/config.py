from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "FaaS Billing"
    debug: bool = False
    database_url: str = "postgresql+psycopg://faas:faas@localhost:5432/faas_billing"
    database_url_test: str | None = None
    max_batch_size: int = 1000
    max_body_bytes: int = Field(default=1048576, ge=1)
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_pool_timeout: int = Field(default=10, ge=1)
    db_connect_timeout: int = Field(default=5, ge=2)
    db_statement_timeout_ms: int = Field(default=5000, ge=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
