"""Klasifikasi dokumen."""

from sqlalchemy import select

from app.models import Document, DocumentClassification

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
