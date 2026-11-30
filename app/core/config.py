"""Konfigurasi aplikasi yang dibaca dari environment atau file .env."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "production"] = "development"

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5433
    postgres_user: str = "scca"
    postgres_password: SecretStr
    postgres_db: str = "chatbot"

    jwt_secret: SecretStr = Field(min_length=32)
    session_minutes: int = Field(default=60, gt=0)
    app_origins: list[str] = []

    seed_password: SecretStr | None = None

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
