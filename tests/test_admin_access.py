"""Seluruh endpoint admin, termasuk yang ditambahkan nanti, hanya untuk administrator."""

import pytest
from sqlalchemy import select

from app.main import app
from app.models import AuditLog

PLACEHOLDERS = {
    "{classification_id}": "1",
    "{role_id}": "1",
    "{user_id}": "00000000-0000-0000-0000-000000000000",
    "{document_id}": "00000000-0000-0000-0000-000000000000",
}


def get_routes():
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/admin"):
            for name, value in PLACEHOLDERS.items():
                path = path.replace(name, value)
            yield from ((method.upper(), path) for method in methods)


ROUTES = list(get_routes())


def send(client, method, path, **options):
    body = {"json": {}} if method in ("POST", "PUT") else {}
    return client.request(method, path, **body, **options)


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_tanpa_login_ditolak(seeded, client, method, path):
    assert send(client, method, path).status_code == 401


@pytest.mark.parametrize("username", ["alex_ceo", "auditor_int"])
@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_selain_admin_ditolak_dan_tercatat(login, client, seeded, username, method, path):
    login(username)
    assert send(client, method, path).status_code == 403
    (log,) = seeded.scalars(select(AuditLog).where(AuditLog.action == "ACCESS_DENIED"))
    assert log.username_snapshot == username
    assert log.detail == f"{method} {path}"


@pytest.mark.parametrize(("method", "path"), [r for r in ROUTES if r[0] != "GET"])
def test_origin_asing_ditolak(admin, method, path):
    headers = {"Origin": "https://jahat.test"}
    response = send(admin, method, path, headers=headers)
    assert response.status_code == 403
    assert "origin" in response.json()["message"]


def test_daftar_endpoint_tidak_kosong():
    assert ROUTES
