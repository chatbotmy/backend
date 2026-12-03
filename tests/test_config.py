"""Pemisahan kredensial pemilik database dan role aplikasi."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings

APP_PASSWORD = "sandi-api"  # noqa: S105
OWNER_PASSWORD = "sandi-pemilik"  # noqa: S105
BASE = {
    "_env_file": None,
    "postgres_user": "pemilik",
    "postgres_password": OWNER_PASSWORD,
    "jwt_secret": "x" * 32,
}


def test_tanpa_role_aplikasi_memakai_pemilik():
    settings = Settings(**BASE)
    assert settings.database_url.username == "pemilik"
    assert settings.owner_database_url.username == "pemilik"


def test_role_aplikasi_dipakai_untuk_koneksi():
    settings = Settings(**BASE, app_db_user="scca_api", app_db_password=APP_PASSWORD)
    assert settings.database_url.username == "scca_api"
    assert settings.database_url.password == APP_PASSWORD
    assert settings.owner_database_url.username == "pemilik"
    assert settings.owner_database_url.password == OWNER_PASSWORD
    assert settings.database_url.database == settings.owner_database_url.database


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"app_db_user": "scca_api"}, "harus diisi bersamaan"),
        ({"app_db_password": "sandi"}, "harus diisi bersamaan"),
        ({"app_db_user": "pemilik", "app_db_password": "sandi"}, "tidak boleh sama"),
        ({"app_env": "production"}, "Production wajib"),
        ({"app_db_user": "Bukan Nama", "app_db_password": "sandi"}, "pattern"),
        ({"app_db_user": "a;drop", "app_db_password": "sandi"}, "pattern"),
    ],
)
def test_konfigurasi_ditolak(extra, message):
    with pytest.raises(ValidationError, match=message):
        Settings(**BASE, **extra)


def test_production_dengan_role_aplikasi():
    settings = Settings(
        **BASE, app_env="production", app_db_user="scca_api", app_db_password=APP_PASSWORD
    )
    assert settings.database_url.username == "scca_api"


def from_file(tmp_path: Path, content: str) -> Settings:
    path = tmp_path / ".env"
    path.write_text(f"POSTGRES_PASSWORD=x\nJWT_SECRET={'x' * 32}\n{content}")
    return Settings(_env_file=path)


def test_nilai_kosong_di_env_dianggap_tidak_diisi(tmp_path):
    settings = from_file(tmp_path, "LLM_API_KEY=\nSEED_PASSWORD=\nAPP_DB_USER=\nAPP_DB_PASSWORD=\n")
    assert settings.llm_api_key is None
    assert settings.seed_password is None
    assert settings.database_url.username == settings.postgres_user


def test_password_role_aplikasi_kosong_ditolak(tmp_path):
    with pytest.raises(ValidationError, match="harus diisi bersamaan"):
        from_file(tmp_path, "APP_DB_USER=scca_api\nAPP_DB_PASSWORD=\n")


def test_container_api_tanpa_password_pemilik():
    settings = Settings(
        _env_file=None,
        jwt_secret="x" * 32,
        app_env="production",
        app_db_user="scca_api",
        app_db_password=APP_PASSWORD,
    )
    assert settings.database_url.username == "scca_api"
    with pytest.raises(ValueError, match="POSTGRES_PASSWORD diperlukan"):
        settings.owner_database_url  # noqa: B018


def test_tanpa_kredensial_database_ditolak():
    with pytest.raises(ValidationError, match="Isi POSTGRES_PASSWORD"):
        Settings(_env_file=None, jwt_secret="x" * 32)


def test_alamat_server_bawaan_hanya_lokal():
    settings = Settings(**BASE)
    assert (settings.app_host, settings.app_port) == ("127.0.0.1", 8001)
