"""Batas ukuran body permintaan."""

import pytest

from app.core.body_limit import MAX_BODY_BYTES

TOO_LARGE = {"message": "Ukuran data yang dikirim terlalu besar."}


def chunks(size):
    for _ in range(size // 1024):
        yield b" " * 1024


@pytest.mark.parametrize("path", ["/api/login", "/api/chat"])
def test_body_terlalu_besar_ditolak(seeded, client, path):
    response = client.post(path, content=b" " * (MAX_BODY_BYTES + 1))
    assert response.status_code == 413
    assert response.json() == TOO_LARGE


def test_body_tanpa_content_length_tetap_dibatasi(seeded, client):
    response = client.post(
        "/api/login",
        content=chunks(MAX_BODY_BYTES + 2048),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json() == TOO_LARGE


def test_tepat_di_batas_diterima(seeded, client):
    body = b'{"username": "karyawan_user", "password": "Salah1234"}'
    response = client.post(
        "/api/login",
        content=body.ljust(MAX_BODY_BYTES),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 401


def test_batas_unggah_hanya_untuk_endpoint_unggah(admin):
    body = b" " * (MAX_BODY_BYTES + 1)
    assert admin.post("/api/admin/documents", content=body).status_code == 422
    assert admin.put("/api/admin/documents", content=body).status_code == 413
