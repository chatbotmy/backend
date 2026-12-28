"""Konfigurasi aplikasi yang dibaca dari environment atau file .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, IPvAnyNetwork, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    app_env: Literal["development", "production"] = "development"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8001, gt=0, lt=65536)

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5433
    postgres_user: str = "scca"
    postgres_password: SecretStr | None = None
    postgres_db: str = "chatbot"

    app_db_user: str | None = Field(default=None, pattern=r"^[a-z_][a-z0-9_]{0,62}$")
    app_db_password: SecretStr | None = None

    jwt_secret: SecretStr = Field(min_length=32)
    session_minutes: int = Field(default=60, gt=0)
    app_origins: list[str] = []
    trusted_proxies: list[IPvAnyNetwork] = []

    seed_password: SecretStr | None = None

    document_storage_dir: Path = Path("storage/documents")
    max_upload_mb: int = Field(default=25, gt=0)

    embedding_model: str = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
    embedding_cache_dir: Path = Path("storage/models")

    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "deepseek/deepseek-v4.1-flash"
    llm_fallback_api_key: SecretStr | None = None
    llm_fallback_base_url: str | None = None
    llm_fallback_model: str | None = None
    llm_fallback2_api_key: SecretStr | None = None
    llm_fallback2_base_url: str | None = None
    llm_fallback2_model: str | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0)
    retrieval_top_k: int = Field(default=6, gt=0, le=20)
    retrieval_min_similarity: float = Field(default=0.25, ge=-1, le=1)
    max_questions_per_hour: int = Field(default=60, gt=0)

    audit_retention_days: int = Field(default=365, ge=30)

    @model_validator(mode="after")
    def check_app_role(self) -> "Settings":
        if self.postgres_password is None and self.app_db_user is None:
            raise ValueError("Isi POSTGRES_PASSWORD, atau APP_DB_USER dan APP_DB_PASSWORD.")
        if (self.app_db_user is None) != (self.app_db_password is None):
            raise ValueError("APP_DB_USER dan APP_DB_PASSWORD harus diisi bersamaan.")
        if self.app_db_user == self.postgres_user:
            raise ValueError("APP_DB_USER tidak boleh sama dengan POSTGRES_USER.")
        if self.is_production and self.app_db_user is None:
            raise ValueError("Production wajib memakai APP_DB_USER, bukan pemilik database.")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def owner_database_url(self) -> URL:
        """Pemilik skema. Hanya untuk migrasi, pembuatan role, dan retensi audit."""
        if self.postgres_password is None:
            raise ValueError("POSTGRES_PASSWORD diperlukan untuk koneksi pemilik database.")
        return self._url(self.postgres_user, self.postgres_password)

    def _url(self, username: str, password: SecretStr) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=username,
            password=password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def database_url(self) -> URL:
        """Koneksi aplikasi. Memakai role terbatas jika APP_DB_USER diisi."""
        if self.app_db_user is None or self.app_db_password is None:
            return self.owner_database_url
        return self._url(self.app_db_user, self.app_db_password)


@lru_cache
def get_settings() -> Settings:
    return Settings()
