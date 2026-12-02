"""Klasifikasi dokumen."""

import pytest
from sqlalchemy import func, select

from app.models import AuditLog, Document, DocumentClassification, Role

URL = "/api/admin/classifications"


def get_row(db, name="Sales"):
    return db.scalar(select(DocumentClassification).where(DocumentClassification.name == name))


def add_document(db, *names):
    rows = [get_row(db, name) for name in names]
    db.add(
        Document(
            file_name="a.pdf",
            file_type="PDF",
            file_size_bytes=1,
            storage_path="x",
            classifications=rows,
        )
    )
    db.flush()


def test_daftar_dengan_jumlah_dokumen(admin, seeded):
    add_document(seeded, "HR", "Confidential")
    add_document(seeded, "HR")
    items = admin.get(URL).json()
    assert [item["name"] for item in items] == [
        "Public",
        "HR",
        "Finance",
        "Legal",
        "IT",
        "Sales",
        "Confidential",
    ]
    assert [item["documentCount"] for item in items] == [0, 2, 0, 0, 0, 0, 1]
    assert items[6] == {
        "classificationId": get_row(seeded, "Confidential").classification_id,
        "name": "Confidential",
        "level": "Critical",
        "description": "Dokumen rahasia tingkat tinggi",
        "documentCount": 1,
    }


def test_tambah(admin, seeded, audit):
    body = {"name": "  Riset​   Produk ", "level": "Critical", "description": " satu\ndua "}
    response = admin.post(URL, json=body)
    assert response.status_code == 201
    row = get_row(seeded, "Riset Produk")
    assert response.json() == {
        "classificationId": row.classification_id,
        "name": "Riset Produk",
        "level": "Critical",
        "description": "satu\ndua",
        "documentCount": 0,
    }
    assert row.level == "CRITICAL"
    log = audit("CLASSIFICATION_CREATED")
    assert "Riset Produk" in log.detail
    assert "CRITICAL" in log.detail


def test_tambah_dengan_nilai_bawaan(admin):
    body = admin.post(URL, json={"name": "x" * 50, "description": "  "}).json()
    assert body["level"] == "Medium"
    assert body["description"] is None


def test_klasifikasi_baru_tidak_memberi_akses_ke_peran(admin, seeded):
    before = seeded.scalar(select(func.count()).select_from(Role.permissions.property.secondary))
    admin.post(URL, json={"name": "Baru"})
    after = seeded.scalar(select(func.count()).select_from(Role.permissions.property.secondary))
    assert after == before


@pytest.mark.parametrize("name", ["Finance", "FINANCE", " finance "])
def test_nama_ganda_ditolak(admin, seeded, name):
    response = admin.post(URL, json={"name": name})
    assert response.status_code == 409
    assert response.json()["fields"] == ["name"]
    assert seeded.scalar(select(func.count()).select_from(DocumentClassification)) == 7
    assert admin.post(URL, json={"name": "Lain"}).status_code == 201


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "name"),
        ({"name": ""}, "name"),
        ({"name": " ​\x00 "}, "name"),
        ({"name": "x" * 51}, "name"),
        ({"name": 1}, "name"),
        ({"name": "A", "level": "Rahasia"}, "level"),
        ({"name": "A", "level": "CRITICAL"}, "level"),
        ({"name": "A", "description": "x" * 501}, "description"),
    ],
)
def test_input_tidak_valid(admin, seeded, body, field):
    response = admin.post(URL, json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert seeded.scalar(select(func.count()).select_from(DocumentClassification)) == 7


def test_hapus_mencabut_izin_dari_peran(admin, seeded, audit):
    row_id = get_row(seeded).classification_id
    assert admin.delete(f"{URL}/{row_id}").status_code == 204
    assert get_row(seeded) is None
    assert seeded.scalar(select(func.count()).select_from(DocumentClassification)) == 6
    seeded.expire_all()
    ceo = seeded.scalar(select(Role).where(Role.role_name == "CEO"))
    assert "Sales" not in [row.name for row in ceo.permissions]
    assert len(ceo.permissions) == 6
    assert audit("CLASSIFICATION_DELETED").detail == "Klasifikasi Sales, dicabut dari peran: CEO"


def test_yang_masih_dipakai_tidak_bisa_dihapus(admin, seeded):
    add_document(seeded, "Sales", "HR")
    add_document(seeded, "Sales")
    add_document(seeded, "HR")
    response = admin.delete(f"{URL}/{get_row(seeded).classification_id}")
    assert response.status_code == 409
    assert "2 dokumen" in response.json()["message"]
    assert get_row(seeded) is not None
    deleted = select(AuditLog).where(AuditLog.action == "CLASSIFICATION_DELETED")
    assert seeded.scalar(deleted) is None


def test_hapus_yang_tidak_ada(admin):
    assert admin.delete(f"{URL}/999999").status_code == 404


@pytest.mark.parametrize("value", ["0", "-1", "abc", "2147483648", "99999999999999999999"])
def test_id_tidak_valid(admin, value):
    assert admin.delete(f"{URL}/{value}").status_code == 422
