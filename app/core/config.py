"""Konfigurasi aplikasi yang dibaca dari environment atau file .env."""

from functools import lru_cache
from pathlib import Path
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

    document_storage_dir: Path = Path("storage/documents")
    max_upload_mb: int = Field(default=25, gt=0)

    embedding_model: str = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
    embedding_cache_dir: Path = Path("storage/models")

    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "deepseek/deepseek-v4.1-flash"
    llm_timeout_seconds: float = Field(default=30, gt=0)
    retrieval_top_k: int = Field(default=6, gt=0, le=20)
    retrieval_min_similarity: float = Field(default=0.25, ge=-1, le=1)
    max_questions_per_hour: int = Field(default=60, gt=0)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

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
