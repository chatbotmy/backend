"""Pemeriksaan isi berkas. Ekstensi dan Content-Type dari klien tidak dipercaya."""

import codecs
import zipfile
from pathlib import PurePosixPath
from typing import BinaryIO

from app.core.exceptions import InvalidInputError
from app.schemas.common import one_line

MAX_NAME_LENGTH = 255
MAX_ZIP_ENTRIES = 5000
MAX_ZIP_BYTES = 200 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024
ZIP_MAIN_PART = {"DOCX": "word/document.xml", "XLSX": "xl/workbook.xml"}
MEDIA_TYPES = {
    "PDF": "application/pdf",
    "DOCX": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "XLSX": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "TXT": "text/plain; charset=utf-8",
}


def clean_file_name(value: str | None) -> str:
    """Nama hanya untuk ditampilkan. Lokasi penyimpanan tidak memakai nama ini."""
    name = one_line(PurePosixPath((value or "").replace("\\", "/")).name)
    if not name or len(name) > MAX_NAME_LENGTH:
        raise InvalidInputError("Nama berkas tidak valid.", "name")
    return name


def ensure_matching_extension(name: str, detected_type: str) -> str:
    """Pastikan nama tampilan valid dan memakai ekstensi yang cocok dengan berkas asli."""
    if name.startswith(".") or name in {".", ".."}:
        raise InvalidInputError("Nama berkas tidak valid.", "name")
    path = PurePosixPath(name)
    if not path.stem or path.stem in {".", ".."}:
        raise InvalidInputError("Nama berkas tidak valid.", "name")
    expected_ext = f".{detected_type.lower()}"
    suffix = path.suffix.lower()
    if not suffix:
        candidate = f"{name}{expected_ext}"
        if len(candidate) > MAX_NAME_LENGTH:
            raise InvalidInputError("Nama berkas terlalu panjang.", "name")
        return candidate
    if suffix != expected_ext:
        raise InvalidInputError(
            f"Ekstensi nama berkas ({suffix}) harus sesuai dengan berkas asli ({expected_ext}).",
            "name",
        )
    return name


def detect(name: str, source: BinaryIO) -> str:
    suffix = PurePosixPath(name).suffix
    if not suffix or len(suffix) < 2:
        raise InvalidInputError("Format berkas harus PDF, DOCX, XLSX, atau TXT.", "file")
    file_type = suffix[1:].upper()
    if file_type not in MEDIA_TYPES:
        raise InvalidInputError("Format berkas harus PDF, DOCX, XLSX, atau TXT.", "file")
    checks = {"PDF": _is_pdf, "TXT": _is_text}
    check = checks.get(file_type, lambda file: _is_office(file, ZIP_MAIN_PART[file_type]))
    source.seek(0)
    valid = check(source)
    source.seek(0)
    if not valid:
        raise InvalidInputError(f"Isi berkas bukan {file_type} yang valid.", "file")
    return file_type


def _is_pdf(source: BinaryIO) -> bool:
    return source.read(5) == b"%PDF-"


def _is_text(source: BinaryIO) -> bool:
    decoder = codecs.getincrementaldecoder("utf-8")()
    empty = True
    try:
        while chunk := source.read(CHUNK_BYTES):
            if b"\x00" in chunk:
                return False
            decoder.decode(chunk)
            empty = False
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return not empty


def _is_office(source: BinaryIO, main_part: str) -> bool:
    try:
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
    except Exception:
        return False
    names = {entry.filename for entry in entries}
    return (
        {"[Content_Types].xml", main_part} <= names
        and not any(name.lower().endswith("vbaproject.bin") for name in names)
        and not any(entry.flag_bits & 1 for entry in entries)
        and len(entries) <= MAX_ZIP_ENTRIES
        and sum(entry.file_size for entry in entries) <= MAX_ZIP_BYTES
    )
