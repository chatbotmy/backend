"""Pemisahan kredensial pemilik database dan role aplikasi."""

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
