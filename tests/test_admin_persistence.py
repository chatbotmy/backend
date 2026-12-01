"""Perubahan benar-benar tersimpan. Setiap request memakai koneksi sendiri."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog


@pytest.fixture
def real_admin(real_login):
    return real_login("super_admin")


@pytest.fixture
def logged(real_engine):
    def _logged(action):
        with Session(real_engine) as db:
            return db.scalar(
                select(func.count()).select_from(AuditLog).where(AuditLog.action == action)
            )

    return _logged


def names(client, path):
    body = client.get(f"/api/admin/{path}").json()
    return {item["name"] for item in (body if isinstance(body, list) else body["items"])}


def test_klasifikasi(real_admin, logged):
    assert len(names(real_admin, "classifications")) == 7
    response = real_admin.post("/api/admin/classifications", json={"name": "Baru"})
    assert response.status_code == 201
    assert "Baru" in names(real_admin, "classifications")
    assert logged("CLASSIFICATION_CREATED") == 1
    body = response.json()
    real_admin.delete(f"/api/admin/classifications/{body['classificationId']}")
    assert "Baru" not in names(real_admin, "classifications")
    assert logged("CLASSIFICATION_DELETED") == 1


def test_peran(real_admin, logged):
    assert len(names(real_admin, "roles")) == 6
