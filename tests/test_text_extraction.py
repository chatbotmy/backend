"""Ekstraksi teks dari berkas dokumen."""

import io
import json
import subprocess
import sys

import pytest

from app.services import text_extraction
from app.services.text_extraction import ExtractionError, extract
from tests.documents import make_docx, make_pdf, make_xlsx


@pytest.fixture
def write(tmp_path):
    def _write(content: bytes):
        path = tmp_path / "berkas"
        path.write_bytes(content)
        return path

    return _write


def test_pdf(write):
    blocks = extract(write(make_pdf("Cuti tahunan dua belas hari.", "Diajukan lewat HRIS.")), "PDF")
    assert " ".join(blocks) == "Cuti tahunan dua belas hari. Diajukan lewat HRIS."


def test_docx_dengan_tabel(write):
    content = make_docx(
        ["Kebijakan kerja jarak jauh.", "", "Maksimal  dua\thari."],
        [["Jenis", "Batas"], ["WFH", "2 hari"]],
    )
    assert extract(write(content), "DOCX") == [
        "Kebijakan kerja jarak jauh.",
        "Maksimal dua hari.",
        "Jenis | Batas",
        "WFH | 2 hari",
    ]


def test_xlsx_per_baris_dengan_judul_kolom(write):
    content = make_xlsx(
        {
            "Tarif": [["Golongan", "Uang harian", None], ["A", 500000, None], [None, None, None]],
            "Lain": [["", "Catatan"], ["x", "Kosong di judul"]],
        }
    )
    assert extract(write(content), "XLSX") == [
        "Tarif. Golongan: A; Uang harian: 500000.",
        "Lain. Kolom 1: x; Catatan: Kosong di judul.",
    ]


def test_txt_per_paragraf(write):
    content = b"Paragraf satu\nmasih satu.\n\n\nParagraf dua."
    assert extract(write(content), "TXT") == ["Paragraf satu masih satu.", "Paragraf dua."]


@pytest.mark.parametrize(
    ("file_type", "content"),
    [
        ("PDF", b"%PDF-1.4 rusak"),
        ("DOCX", b"PK\x03\x04rusak"),
        ("XLSX", b"bukan zip"),
        ("TXT", b"\xff\xfe"),
    ],
)
def test_berkas_rusak(write, file_type, content):
    with pytest.raises(ExtractionError, match="tidak dapat dibaca"):
        extract(write(content), file_type)


def test_pdf_terenkripsi_ditolak(write):
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(make_pdf("Rahasia."))))
    writer.encrypt(user_password="", owner_password="pemilik")  # noqa: S106
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(ExtractionError):
        extract(write(buffer.getvalue()), "PDF")


def test_berkas_hilang(tmp_path):
    with pytest.raises(ExtractionError):
        extract(tmp_path / "tidak-ada", "TXT")


def test_waktu_habis(write, monkeypatch):
    def slow(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(ExtractionError, match="Waktu"):
        extract(write(b"x"), "TXT")


def test_proses_anak_tanpa_rahasia_dan_dibatasi_waktu(write, monkeypatch):
    seen = {}

    def capture(command, **kwargs):
        seen.update(kwargs, command=command)
        return subprocess.CompletedProcess(command, 0, b"[]", b"")

    monkeypatch.setenv("LLM_API_KEY", "rahasia")
    monkeypatch.setattr(subprocess, "run", capture)
    extract(write(b"x"), "TXT")
    assert seen["env"] == {"PYTHONIOENCODING": "utf-8"}
    assert seen["timeout"] == text_extraction.TIMEOUT_SECONDS
    assert seen["command"][:3] == [sys.executable, "-m", "app.services.text_extraction"]


def test_teks_terlalu_panjang(write, monkeypatch, capsys):
    path = write(("kata " * 50).encode())
    monkeypatch.setattr(text_extraction, "MAX_CHARACTERS", 100)
    monkeypatch.setattr(sys, "argv", ["x", "TXT", str(path)])
    with pytest.raises(SystemExit) as stopped:
        text_extraction.main()
    assert stopped.value.code == text_extraction.TOO_LONG


def test_kode_keluar_terlalu_panjang(write, monkeypatch):
    def too_long(command, **kwargs):
        return subprocess.CompletedProcess(command, text_extraction.TOO_LONG, b"", b"")

    monkeypatch.setattr(subprocess, "run", too_long)
    with pytest.raises(ExtractionError, match="terlalu panjang"):
        extract(write(b"x"), "TXT")


def test_batas_baris_xlsx(write, monkeypatch, capsys):
    rows = [["No"], *[[number] for number in range(10)]]
    path = write(make_xlsx({"Data": rows}))
    monkeypatch.setattr(text_extraction, "MAX_ROWS", 3)
    monkeypatch.setattr(sys, "argv", ["x", "XLSX", str(path)])
    text_extraction.main()
    assert len(json.loads(capsys.readouterr().out)) == 3
