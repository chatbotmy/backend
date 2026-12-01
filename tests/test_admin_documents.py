"""UC-08 Kelola dokumen."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Document, DocumentClassification

URL = "/api/admin/documents"


def get_ids(db, *names):
    rows = db.scalars(select(DocumentClassification))
    by_name = {row.name: row.classification_id for row in rows}
    return [by_name[name] for name in names]


def add_row(db, name, *classifications, **values):
    ids = get_ids(db, *classifications)
    rows = db.scalars(
        select(DocumentClassification).where(DocumentClassification.classification_id.in_(ids))
    ).all()
    row = Document(
        **{"file_name": name, "file_type": "PDF", "file_size_bytes": 10, "storage_path": "x"}
        | values,
        classifications=list(rows),
    )
    db.add(row)
    db.flush()
    return row


def test_daftar_terbaru_di_atas(admin, seeded):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    old = add_row(seeded, "lama.pdf", "HR", "Public", uploaded_at=now)
    add_row(seeded, "baru.pdf", "Finance", uploaded_at=now + timedelta(days=1))
    body = admin.get(URL).json()
    assert body["total"] == 2
    assert [item["name"] for item in body["items"]] == ["baru.pdf", "lama.pdf"]
    public, hr = get_ids(seeded, "Public", "HR")
    assert body["items"][1] == {
        "documentId": str(old.document_id),
        "name": "lama.pdf",
        "type": "PDF",
        "sizeBytes": 10,
        "classifications": [
            {"classificationId": public, "name": "Public", "level": "Low"},
            {"classificationId": hr, "name": "HR", "level": "Medium"},
        ],
        "indexStatus": "PENDING",
        "indexedAt": None,
        "uploadedAt": "2026-01-01T00:00:00Z",
    }


def test_cari_saring_dan_paginasi(admin, seeded):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    for index, name in enumerate(["Gaji 100%.pdf", "Gaji 2025.pdf", "Cuti.pdf"]):
        classification = "Finance" if name == "Cuti.pdf" else "HR"
        add_row(seeded, name, classification, uploaded_at=now + timedelta(days=index))

    def found(**params):
        body = admin.get(URL, params=params).json()
        return [item["name"] for item in body["items"]], body["total"]

    assert found(search="gaji") == (["Gaji 2025.pdf", "Gaji 100%.pdf"], 2)
    assert found(search="0%") == (["Gaji 100%.pdf"], 1)
    assert found(search="\x00cuti") == (["Cuti.pdf"], 1)
    assert found(classificationId=get_ids(seeded, "Finance")[0]) == (["Cuti.pdf"], 1)
    assert found(limit=1, offset=1) == (["Gaji 2025.pdf"], 3)


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"classificationId": 2147483648}],
)
def test_parameter_daftar_tidak_valid(admin, params):
    assert admin.get(URL, params=params).status_code == 422
