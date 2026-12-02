"""UC-08 Kelola dokumen."""

import errno
import io
import os
import stat
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.main import app
from app.models import AuditLog, Document, DocumentChunk, DocumentClassification, User
from app.services import document_storage, file_type
from app.services.access_policy import accessible_document_ids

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


def office(main_part, *extra):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in ("[Content_Types].xml", main_part, *extra):
            archive.writestr(name, "<xml/>")
    return buffer.getvalue()


PDF = b"%PDF-1.7\nisi dokumen"
DOCX = office("word/document.xml")
XLSX = office("xl/workbook.xml")


def upload(client, db, sent="Panduan.pdf", content=PDF, classes=("Public",), **fields):
    data = {"classificationIds": [str(value) for value in get_ids(db, *classes)]} | fields
    return client.post(URL, files={"file": (sent, content)}, data=data)


def files(storage):
    return sorted(path.name for path in storage.iterdir()) if storage.exists() else []


def count_documents(db):
    return db.scalar(select(func.count()).select_from(Document))


def assert_rejected(response, db, storage, status, field=None):
    assert response.status_code == status
    if field:
        assert response.json()["fields"] == [field]
    assert count_documents(db) == 0
    assert files(storage) == []


@pytest.mark.parametrize(
    ("name", "content", "file_type"),
    [
        ("a.pdf", PDF, "PDF"),
        ("A.PDF", PDF, "PDF"),
        ("a.docx", DOCX, "DOCX"),
        ("a.xlsx", XLSX, "XLSX"),
        ("a.txt", "Halo, café 日本".encode(), "TXT"),
        ("arsip.tar.pdf", PDF, "PDF"),
    ],
)
def test_unggah(admin, seeded, storage, audit, name, content, file_type):
    response = upload(admin, seeded, name, content, ("HR", "Public"))
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == name
    assert body["type"] == file_type
    assert body["sizeBytes"] == len(content)
    assert [item["name"] for item in body["classifications"]] == ["Public", "HR"]
    assert body["indexStatus"] == "PENDING"
    assert files(storage) == [body["documentId"]]
    assert (storage / body["documentId"]).read_bytes() == content
    row = seeded.get(Document, uuid.UUID(body["documentId"]))
    assert row.storage_path == body["documentId"]
    uploader = seeded.scalar(select(User).where(User.username == "super_admin"))
    assert row.uploaded_by == uploader.user_id
    log = audit("DOCUMENT_UPLOADED")
    assert log.documents == [name]
    assert log.detail == f"Dokumen {body['documentId']}, klasifikasi: HR, Public"


def test_berkas_hanya_bisa_dibaca_pemilik_proses(admin, seeded, storage):
    body = upload(admin, seeded).json()
    assert stat.S_IMODE((storage / body["documentId"]).stat().st_mode) == 0o600
    assert stat.S_IMODE(storage.stat().st_mode) == 0o700


def test_akses_mengikuti_klasifikasi(admin, seeded):
    upload(admin, seeded, "gaji.pdf", classes=("HR", "Confidential"))

    def can_read(username):
        user_id = seeded.scalar(select(User.user_id).where(User.username == username))
        return bool(seeded.scalars(accessible_document_ids(user_id)).all())

    assert can_read("alex_ceo")
    assert not can_read("maya_hr")


@pytest.mark.parametrize(
    ("sent", "stored"),
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("..\\..\\rahasia.pdf", "rahasia.pdf"),
        ("/etc/x.pdf", "x.pdf"),
        ("Laporan‮fdp.pdf", "Laporanfdp.pdf"),
        ("a\r\nX-Jahat: 1.pdf", "a X-Jahat: 1.pdf"),
        ("<script>.pdf", "<script>.pdf"),
    ],
)
def test_nama_tampilan_dibersihkan(admin, seeded, storage, sent, stored):
    response = upload(admin, seeded, "x.pdf", name=sent)
    assert response.json()["name"] == stored
    assert files(storage) == [response.json()["documentId"]]


def test_nama_dari_berkas_jika_tidak_diisi(admin, seeded):
    assert upload(admin, seeded, "Asli.pdf", name="").json()["name"] == "Asli.pdf"


@pytest.mark.parametrize("name", [".pdf", "..", "/", "x" * 252 + ".pdf", "a.pdf/"])
def test_nama_tidak_valid(admin, seeded, storage, name):
    response = upload(admin, seeded, "a.pdf", name=name)
    if name == "a.pdf/":
        assert response.json()["name"] == "a.pdf"
    else:
        assert_rejected(response, seeded, storage, 422)


def test_panjang_nama_maksimum(admin, seeded):
    assert upload(admin, seeded, name="x" * 251 + ".pdf").status_code == 201


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("a.xls", b"\xd0\xcf\x11\xe0"),
        ("a.exe", b"MZ"),
        ("a.html", b"<html>"),
        ("a", PDF),
        ("a.pdf", b"MZ bukan pdf"),
        ("a.pdf", b" %PDF-1.7"),
        ("a.pdf", b""),
        ("a.docx", XLSX),
        ("a.xlsx", DOCX),
        ("a.docx", PDF),
        ("a.docx", b"PK\x03\x04rusak"),
        ("a.docx", DOCX[:-10]),
        ("a.docx", office("word/document.xml", "word/vbaProject.bin")),
        ("a.txt", b"halo\x00"),
        ("a.txt", b"\xff\xfe\xfa"),
        ("a.txt", "é".encode()[:1]),
        ("a.txt", b""),
        ("a.pdf", DOCX),
    ],
)
def test_isi_berkas_tidak_valid(admin, seeded, storage, name, content):
    assert_rejected(upload(admin, seeded, name, content), seeded, storage, 422, "file")


def test_docx_tanpa_content_types_ditolak(admin, seeded, storage):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "x")
    response = upload(admin, seeded, "a.docx", buffer.getvalue())
    assert_rejected(response, seeded, storage, 422, "file")


def test_zip_bomb_ditolak(admin, seeded, storage, monkeypatch):
    buffer = io.BytesIO(DOCX)
    with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/media/x", b"0" * 100_000)
    monkeypatch.setattr(file_type, "MAX_ZIP_BYTES", 50_000)
    response = upload(admin, seeded, "a.docx", buffer.getvalue())
    assert_rejected(response, seeded, storage, 422, "file")


def test_zip_terlalu_banyak_entri_ditolak(admin, seeded, storage, monkeypatch):
    monkeypatch.setattr(file_type, "MAX_ZIP_ENTRIES", 2)
    content = office("word/document.xml", "word/a.xml")
    assert_rejected(upload(admin, seeded, "a.docx", content), seeded, storage, 422, "file")
    assert upload(admin, seeded, "a.docx", DOCX).status_code == 201


def test_zip_terenkripsi_ditolak(admin, seeded, storage):
    content = bytearray(DOCX)
    content[content.index(b"PK\x01\x02") + 8] |= 1
    response = upload(admin, seeded, "a.docx", bytes(content))
    assert_rejected(response, seeded, storage, 422, "file")


@pytest.fixture
def one_megabyte(monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    return 1024 * 1024


def test_ukuran_tepat_di_batas(admin, seeded, one_megabyte):
    content = PDF.ljust(one_megabyte, b"x")
    assert upload(admin, seeded, content=content).json()["sizeBytes"] == one_megabyte


def test_ukuran_lewat_satu_byte(admin, seeded, storage, one_megabyte):
    content = PDF.ljust(one_megabyte + 1, b"x")
    assert_rejected(upload(admin, seeded, content=content), seeded, storage, 413)


def test_body_jauh_lewat_batas(admin, seeded, storage, one_megabyte):
    content = PDF.ljust(3 * one_megabyte, b"x")
    assert_rejected(upload(admin, seeded, content=content), seeded, storage, 413)


def test_body_bertahap_lewat_batas(admin, seeded, storage, one_megabyte):
    def body():
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n%PDF-'
        for _ in range(3 * 1024):
            yield b"x" * 1024

    headers = {"Content-Type": "multipart/form-data; boundary=b"}
    response = admin.post(URL, content=body(), headers=headers)
    assert_rejected(response, seeded, storage, 413)


@pytest.mark.parametrize("value", [[], [""], ["abc"], ["0"], ["2147483648"], ["999999"]])
def test_klasifikasi_tidak_valid(admin, seeded, storage, value):
    data = {"classificationIds": value}
    response = admin.post(URL, files={"file": ("a.pdf", PDF)}, data=data)
    assert_rejected(response, seeded, storage, 422, "classificationIds")


def test_klasifikasi_ganda_dianggap_satu(admin, seeded):
    body = upload(admin, seeded, classes=("HR", "HR")).json()
    assert len(body["classifications"]) == 1


@pytest.mark.parametrize(
    "options",
    [
        {"data": {"classificationIds": "1"}},
        {"data": {"classificationIds": "1", "file": "teks"}},
        {"json": {}},
        {"content": b"rusak", "headers": {"Content-Type": "multipart/form-data; boundary=x"}},
        {"content": b"rusak", "headers": {"Content-Type": "multipart/form-data"}},
        {"files": [("file", ("a.pdf", PDF)), ("file", ("b.pdf", PDF))]},
        {"files": {"file": ("a.pdf", PDF), "classificationIds": ("b.pdf", PDF)}},
    ],
)
def test_form_tidak_valid(admin, seeded, storage, options):
    response = admin.post(URL, **options)
    assert_rejected(response, seeded, storage, 422)
    assert set(response.json()) == {"message", "fields"}


def test_hanya_satu_berkas_per_unggahan(admin, seeded, storage):
    response = admin.post(
        URL,
        files=[("file", ("a.pdf", PDF)), ("file", ("b.pdf", PDF))],
        data={"classificationIds": str(get_ids(seeded, "Public")[0])},
    )
    assert_rejected(response, seeded, storage, 422)


@pytest.mark.parametrize("username", [None, "alex_ceo", "auditor_int"])
def test_form_tidak_dibaca_sebelum_login_diperiksa(
    login, client, seeded, storage, monkeypatch, username
):
    def fail(*args, **kwargs):
        raise AssertionError("form dibaca")

    if username:
        login(username)
    monkeypatch.setattr("starlette.requests.Request.form", fail)
    response = upload(client, seeded)
    assert_rejected(response, seeded, storage, 403 if username else 401)


def test_berkas_dibuang_jika_database_gagal(admin, seeded, storage, monkeypatch):
    def fail(*args, **kwargs):
        assert len(files(storage)) == 1
        raise RuntimeError

    monkeypatch.setattr("app.services.audit_service.record", fail)
    with pytest.raises(RuntimeError):
        upload(admin, seeded)
    assert files(storage) == []


def test_berkas_dibuang_jika_disk_penuh(admin, seeded, storage, monkeypatch):
    def fail(descriptor):
        raise OSError(errno.ENOSPC, "penuh")

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(OSError, match="penuh"):
        upload(admin, seeded)
    assert files(storage) == []
    assert count_documents(seeded) == 0


def test_berkas_lama_tidak_ditimpa(storage):
    document_id = uuid.uuid4()
    with document_storage.saved(io.BytesIO(b"lama"), document_id):
        pass
    with pytest.raises(FileExistsError), document_storage.saved(io.BytesIO(b"baru"), document_id):
        pass
    assert document_storage.get_path(document_id).read_bytes() == b"lama"


def file_url(body):
    return f"{URL}/{body['documentId']}/file"


@pytest.mark.parametrize(
    ("name", "content", "media_type"),
    [
        ("a.pdf", PDF, "application/pdf"),
        ("a.txt", b"<script>alert(1)</script>", "text/plain; charset=utf-8"),
        ("a.docx", DOCX, file_type.MEDIA_TYPES["DOCX"]),
        ("a.xlsx", XLSX, file_type.MEDIA_TYPES["XLSX"]),
    ],
)
def test_lihat_berkas(admin, seeded, audit, name, content, media_type):
    body = upload(admin, seeded, name, content).json()
    response = admin.get(file_url(body))
    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"] == media_type
    assert response.headers["content-disposition"] == f'attachment; filename="{name}"'
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    log = audit("DOCUMENT_VIEWED")
    assert log.documents == [name]
    assert body["documentId"] in log.detail


@pytest.mark.parametrize("name", ["Gaji “2025” é日.pdf", 'a"; filename=b.exe.pdf'])
def test_nama_berkas_aman_di_header(admin, seeded, name):
    body = upload(admin, seeded, "x.pdf", name=name).json()
    header = admin.get(file_url(body)).headers["content-disposition"]
    assert header == f"attachment; filename*=utf-8''{quote(name)}"


def test_berkas_hilang_dari_penyimpanan(admin, seeded, storage):
    body = upload(admin, seeded).json()
    (storage / body["documentId"]).unlink()
    assert admin.get(file_url(body)).status_code == 404
    assert seeded.scalar(select(AuditLog).where(AuditLog.action == "DOCUMENT_VIEWED")) is None


def test_berkas_tanpa_baris_database_tidak_bisa_dibuka(admin, seeded, storage):
    storage.mkdir()
    document_id = uuid.uuid4()
    (storage / str(document_id)).write_bytes(b"yatim")
    assert admin.get(f"{URL}/{document_id}/file").status_code == 404


@pytest.mark.parametrize("value", ["bukan-uuid", "..%2f..%2fetc%2fpasswd"])
def test_id_berkas_tidak_valid(admin, value):
    assert admin.get(f"{URL}/{value}/file").status_code in (404, 422)


def put(client, document_id, ids):
    return client.put(f"{URL}/{document_id}", json={"classificationIds": ids})


def test_ubah_klasifikasi_langsung_mengubah_akses(admin, seeded, audit):
    body = upload(admin, seeded, classes=("Public",)).json()

    def can_read(username):
        user_id = seeded.scalar(select(User.user_id).where(User.username == username))
        return bool(seeded.scalars(accessible_document_ids(user_id)).all())

    assert can_read("lia_umum")
    other = upload(admin, seeded, "lain.pdf", classes=("Legal",)).json()
    response = put(admin, body["documentId"], get_ids(seeded, "HR", "Confidential"))
    assert response.status_code == 200
    assert [item["name"] for item in response.json()["classifications"]] == ["HR", "Confidential"]
    assert not can_read("lia_umum")
    assert not can_read("maya_hr")
    assert can_read("alex_ceo")
    items = {item["documentId"]: item for item in admin.get(URL).json()["items"]}
    assert [c["name"] for c in items[other["documentId"]]["classifications"]] == ["Legal"]
    log = audit("DOCUMENT_UPDATED")
    assert log.documents == ["Panduan.pdf"]
    assert log.detail == (
        f"Dokumen {body['documentId']}, klasifikasi: [Public] menjadi [Confidential, HR]"
    )


@pytest.mark.parametrize("ids", [[], [0], ["1"], [999999], [2147483648], None])
def test_ubah_klasifikasi_tidak_valid(admin, seeded, ids):
    document_id = upload(admin, seeded).json()["documentId"]
    response = put(admin, document_id, ids)
    assert response.status_code == 422
    assert response.json()["fields"] == ["classificationIds"]
    (item,) = admin.get(URL).json()["items"]
    assert [c["name"] for c in item["classifications"]] == ["Public"]


def test_ubah_yang_tidak_ada(admin, seeded):
    ids = get_ids(seeded, "HR")
    assert put(admin, uuid.uuid4(), ids).status_code == 404
    assert put(admin, "bukan-uuid", ids).status_code == 422


def test_hapus_dokumen_beserta_berkas_dan_potongan(admin, seeded, storage, audit):
    removed = upload(admin, seeded, "hapus.pdf").json()["documentId"]
    kept = upload(admin, seeded, "simpan.pdf").json()["documentId"]
    seeded.add(DocumentChunk(document_id=uuid.UUID(removed), chunk_index=0, chunk_text="isi"))
    seeded.flush()
    assert admin.delete(f"{URL}/{removed}").status_code == 204
    assert files(storage) == [kept]
    assert [item["documentId"] for item in admin.get(URL).json()["items"]] == [kept]
    assert seeded.scalar(select(func.count()).select_from(DocumentChunk)) == 0
    assert admin.get(f"{URL}/{removed}/file").status_code == 404
    assert admin.delete(f"{URL}/{removed}").status_code == 404
    log = audit("DOCUMENT_DELETED")
    assert log.documents == ["hapus.pdf"]
    assert removed in log.detail


def test_hapus_tetap_berhasil_jika_berkas_sudah_hilang(admin, seeded, storage, caplog):
    document_id = upload(admin, seeded).json()["documentId"]
    (storage / document_id).unlink()
    assert admin.delete(f"{URL}/{document_id}").status_code == 204
    assert document_id not in "".join(
        r.getMessage() for r in caplog.records if r.levelname == "ERROR"
    )
    assert count_documents(seeded) == 0


def test_hapus_tetap_berhasil_jika_disk_bermasalah(admin, seeded, monkeypatch, caplog):
    document_id = upload(admin, seeded).json()["documentId"]

    def fail(*args, **kwargs):
        raise OSError(errno.EIO, "rusak")

    monkeypatch.setattr("pathlib.Path.unlink", fail)
    assert admin.delete(f"{URL}/{document_id}").status_code == 204
    assert count_documents(seeded) == 0
    assert document_id in caplog.text


def test_berkas_dipertahankan_jika_database_gagal(admin, seeded, storage, monkeypatch):
    document_id = upload(admin, seeded).json()["documentId"]

    def fail(*args, **kwargs):
        raise RuntimeError

    monkeypatch.setattr("app.services.audit_service.record", fail)
    quiet = TestClient(app, cookies=dict(admin.cookies), raise_server_exceptions=False)
    assert quiet.delete(f"{URL}/{document_id}").status_code == 500
    assert files(storage) == [document_id]


def test_hapus_yang_tidak_ada(admin):
    assert admin.delete(f"{URL}/{uuid.uuid4()}").status_code == 404
