"""RBAC: pembatasan jenis pengguna dan akses dokumen."""

from collections.abc import Iterator
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError

from app.core.database import get_db
from app.core.dependencies import require_types
from app.main import create_app
from app.models import (
    AuditLog,
    AuditStatus,
    Document,
    DocumentClassification,
    Role,
    User,
    UserType,
)
from app.services.access_policy import accessible_document_ids
from app.services.auth_service import CurrentUser
from tests.conftest import TEST_PASSWORD

DOCUMENTS = {
    "panduan": ["Public", "HR"],
    "keuangan": ["Finance"],
    "kontrak": ["Legal", "Finance"],
    "gaji": ["HR", "Confidential"],
    "merger": ["Confidential"],
    "jaringan": ["IT"],
    "penawaran": ["Sales"],
    "tanpa_klasifikasi": [],
}
EXPECTED = {
    "alex_ceo": set(DOCUMENTS) - {"tanpa_klasifikasi"},
    "karyawan_user": {"panduan", "keuangan", "kontrak"},
    "maya_hr": {"panduan"},
    "bagus_legal": {"panduan", "kontrak"},
    "eko_it": {"panduan", "jaringan"},
    "lia_umum": {"panduan"},
    "super_admin": set(),
    "auditor_int": set(),
}


@pytest.fixture
def documents(seeded):
    tags = {c.name: c for c in seeded.scalars(select(DocumentClassification))}
    for name, classifications in DOCUMENTS.items():
        seeded.add(
            Document(
                file_name=name,
                file_type="PDF",
                file_size_bytes=1,
                storage_path="x",
                classifications=[tags[c] for c in classifications],
            )
        )
    seeded.flush()
    return seeded


def readable(db, username) -> set[str]:
    user_id = db.scalar(select(User.user_id).where(User.username == username))
    ids = accessible_document_ids(user_id)
    return set(db.scalars(select(Document.file_name).where(Document.document_id.in_(ids))))


@pytest.mark.parametrize("username", EXPECTED)
def test_matriks_akses_dokumen(documents, username):
    assert readable(documents, username) == EXPECTED[username]


def test_confidential_saja_tidak_membuka_dokumen_departemen(documents):
    """Punya Confidential tanpa HR tetap tidak boleh membaca [HR, Confidential]."""
    role = documents.scalars(select(Role).where(Role.role_name == "IT Security")).one()
    confidential = select(DocumentClassification).where(
        DocumentClassification.name == "Confidential"
    )
    role.permissions.append(documents.scalars(confidential).one())
    documents.flush()
    assert readable(documents, "eko_it") == {"panduan", "jaringan", "merger"}


def test_semua_klasifikasi_critical_wajib_dimiliki(documents):
    documents.execute(
        update(DocumentClassification)
        .where(DocumentClassification.name.in_(["Legal", "Finance"]))
        .values(level="CRITICAL")
    )
    assert "kontrak" not in readable(documents, "karyawan_user")
    assert "kontrak" not in readable(documents, "bagus_legal")
    assert "kontrak" in readable(documents, "alex_ceo")


def test_izin_dicabut_langsung_berlaku(documents):
    role = documents.scalars(select(Role).where(Role.role_name == "Finance")).one()
    role.permissions = []
    documents.flush()
    assert readable(documents, "karyawan_user") == set()


@pytest.mark.parametrize("values", [{"is_active": False}, {"deleted_at": func.now()}])
def test_akun_nonaktif_tidak_mendapat_dokumen(documents, values):
    documents.execute(update(User).where(User.username == "alex_ceo").values(**values))
    assert readable(documents, "alex_ceo") == set()


@pytest.fixture
def typed_client(seeded) -> Iterator[TestClient]:
    app = create_app()
    for user_type in UserType:
        guard = require_types(user_type)

        def endpoint(current: Annotated[CurrentUser, Depends(guard)]) -> str:
            return current.user.username

        app.get(f"/api/only/{user_type.lower()}")(endpoint)
    app.dependency_overrides[get_db] = lambda: seeded
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize("target", list(UserType))
@pytest.mark.parametrize(
    ("username", "user_type"),
    [
        ("karyawan_user", UserType.KARYAWAN),
        ("super_admin", UserType.ADMINISTRATOR),
        ("auditor_int", UserType.AUDITOR),
    ],
)
def test_hanya_jenis_pengguna_yang_sesuai(typed_client, seeded, username, user_type, target):
    typed_client.post("/api/login", json={"username": username, "password": TEST_PASSWORD})
    path = f"/api/only/{target.lower()}"
    response = typed_client.get(path)
    seeded.rollback()
    denied = seeded.scalars(select(AuditLog).where(AuditLog.action == "ACCESS_DENIED")).all()
    if user_type == target:
        assert (response.status_code, response.json()) == (200, username)
        assert denied == []
    else:
        assert response.status_code == 403
        assert [(d.username_snapshot, d.status, d.detail) for d in denied] == [
            (username, AuditStatus.GAGAL, f"GET {path}")
        ]


def test_tanpa_login_mendapat_401_bukan_403(typed_client):
    assert typed_client.get("/api/only/administrator").status_code == 401


@pytest.mark.parametrize(
    ("origin", "env", "expected"),
    [
        ("http://localhost:5173", "development", 401),
        (None, "development", 401),
        ("https://jahat.test", "development", 403),
        ("http://localhost:5173.jahat.test", "development", 403),
        ("null", "development", 403),
        (None, "production", 403),
        ("http://localhost:5173", "production", 401),
    ],
)
def test_pemeriksaan_origin(client, monkeypatch, origin, env, expected):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "app_env", env)
    monkeypatch.setattr(get_settings(), "app_origins", ["http://localhost:5173"])
    headers = {"Origin": origin} if origin else {}
    assert client.post("/api/logout", headers=headers).status_code == expected


def test_get_dari_origin_lain_tidak_diberi_izin_cors(client):
    response = client.get("/api/me", headers={"Origin": "https://jahat.test"})
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET detail = 'diubah'",
        "UPDATE audit_logs SET user_id = NULL",
        "UPDATE audit_logs SET status = 'BERHASIL'",
        "DELETE FROM audit_logs",
        "TRUNCATE audit_logs",
    ],
)
def test_audit_log_tidak_bisa_diubah_pemilik(owner_db, statement):
    """Trigger tetap menolak walaupun pelakunya pemilik tabel."""
    user = owner_db.scalars(select(User).where(User.username == "karyawan_user")).one()
    owner_db.add(AuditLog(user_id=user.user_id, action="X", status=AuditStatus.GAGAL))
    owner_db.flush()
    with pytest.raises(DBAPIError, match="hanya boleh ditambah"):
        owner_db.execute(text(statement))


def test_audit_log_dilepas_saat_user_dihapus(seeded):
    user = seeded.scalars(select(User).where(User.username == "karyawan_user")).one()
    log = AuditLog(
        user_id=user.user_id, username_snapshot="x", action="X", status=AuditStatus.GAGAL
    )
    seeded.add(log)
    seeded.flush()
    seeded.execute(delete(User).where(User.user_id == user.user_id))
    seeded.refresh(log)
    assert (log.user_id, log.username_snapshot) == (None, "x")


def test_galat_server_tidak_membocorkan_detail(db):
    app = create_app()

    @app.get("/api/rusak")
    def broken() -> None:
        raise RuntimeError("rahasia-internal")

    response = TestClient(app, raise_server_exceptions=False).get("/api/rusak")
    assert response.status_code == 500
    assert response.json() == {"message": "Terjadi kesalahan server."}
