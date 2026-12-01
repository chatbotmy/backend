"""Perubahan benar-benar tersimpan. Setiap request memakai koneksi sendiri."""

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import AuditLog, DocumentClassification
from app.services import classification_service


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
    fields = {"name": "Baru", "classificationIds": []}
    response = real_admin.post("/api/admin/roles", json=fields)
    assert response.status_code == 201
    assert "Baru" in names(real_admin, "roles")
    assert logged("ROLE_CREATED") == 1
    body = response.json()
    real_admin.put(f"/api/admin/roles/{body['roleId']}", json=fields | {"name": "Ubah"})
    assert "Ubah" in names(real_admin, "roles")
    assert logged("ROLE_UPDATED") == 1
    real_admin.delete(f"/api/admin/roles/{body['roleId']}")
    assert "Ubah" not in names(real_admin, "roles")
    assert logged("ROLE_DELETED") == 1


def test_karyawan(real_admin, logged):
    assert len(names(real_admin, "users")) == 6
    role_id = real_admin.get("/api/admin/users").json()["items"][0]["roleId"]
    fields = {"name": "Baru", "email": "baru@company.com", "roleId": role_id}
    account = fields | {"username": "akun_baru", "password": "Awal12345"}
    response = real_admin.post("/api/admin/users", json=account)
    assert response.status_code == 201
    assert "Baru" in names(real_admin, "users")
    assert logged("USER_CREATED") == 1
    body = response.json()
    update = fields | {"name": "Ubah", "status": "Nonaktif"}
    real_admin.put(f"/api/admin/users/{body['userId']}", json=update)
    assert "Ubah" in names(real_admin, "users")
    assert logged("USER_UPDATED") == 1
    real_admin.delete(f"/api/admin/users/{body['userId']}")
    assert "Ubah" not in names(real_admin, "users")
    assert logged("USER_DELETED") == 1


def test_dokumen(real_admin, logged):
    assert names(real_admin, "documents") == set()
    ids = [item["classificationId"] for item in real_admin.get("/api/admin/classifications").json()]
    response = real_admin.post(
        "/api/admin/documents",
        files={"file": ("a.pdf", b"%PDF-1.7")},
        data={"classificationIds": str(ids[0])},
    )
    assert response.status_code == 201
    assert names(real_admin, "documents") == {"a.pdf"}
    assert logged("DOCUMENT_UPLOADED") == 1
    url = f"/api/admin/documents/{response.json()['documentId']}"
    assert real_admin.get(f"{url}/file").content == b"%PDF-1.7"
    assert logged("DOCUMENT_VIEWED") == 1
    real_admin.put(url, json={"classificationIds": ids[1:3]})
    (item,) = real_admin.get("/api/admin/documents").json()["items"]
    assert [c["classificationId"] for c in item["classifications"]] == ids[1:3]
    assert logged("DOCUMENT_UPDATED") == 1
    real_admin.delete(url)
    assert names(real_admin, "documents") == set()
    assert logged("DOCUMENT_DELETED") == 1


def test_klasifikasi_yang_sedang_dipakai_tidak_bisa_dihapus_bersamaan(real_admin, real_engine):
    with Session(real_engine) as writer, Session(real_engine) as other:
        row_id = writer.scalar(select(DocumentClassification.classification_id).limit(1))
        classification_service.get_classifications(writer, [row_id])
        other.execute(text("SET lock_timeout = '300ms'"))
        with pytest.raises(OperationalError, match="lock timeout"):
            other.execute(
                delete(DocumentClassification).where(
                    DocumentClassification.classification_id == row_id
                )
            )
