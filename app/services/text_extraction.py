"""Ekstraksi teks dokumen, di proses terpisah agar berkas rusak tidak menggantung server."""

import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

TIMEOUT_SECONDS = 120
MAX_CHARACTERS = 5_000_000
MAX_PAGES = 2000
MAX_ROWS = 100_000
TOO_LONG = 3


class ExtractionError(Exception):
    pass


def extract(path: Path, file_type: str) -> list[str]:
    """Mengembalikan blok teks: paragraf, halaman, atau baris tabel."""
    try:
        result = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "app.services.text_extraction", file_type, str(path)],
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
            env={"PYTHONIOENCODING": "utf-8"},
        )
    except subprocess.TimeoutExpired as error:
        raise ExtractionError("Waktu membaca berkas habis.") from error
    if result.returncode == TOO_LONG:
        raise ExtractionError("Teks dokumen terlalu panjang.")
    if result.returncode != 0:
        raise ExtractionError("Berkas tidak dapat dibaca.")
    return json.loads(result.stdout)


def _read_pdf(path: Path) -> Iterator[str]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ValueError("PDF terenkripsi")
    for page in reader.pages[:MAX_PAGES]:
        yield page.extract_text() or ""


def _read_docx(path: Path) -> Iterator[str]:
    import docx

    document = docx.Document(str(path))
    for paragraph in document.paragraphs:
        yield paragraph.text
    for table in document.tables:
        for row in table.rows:
            yield " | ".join(cell.text for cell in row.cells)


def _read_xlsx(path: Path) -> Iterator[str]:
    from openpyxl import load_workbook

    with path.open("rb") as handle:
        yield from _read_workbook(load_workbook(handle, read_only=True, data_only=True))


def _read_workbook(workbook) -> Iterator[str]:
    """Berkas dibuka sebagai stream, karena nama berkas di disk tidak berekstensi."""
    try:
        for sheet in workbook.worksheets:
            rows = sheet.iter_rows(values_only=True)
            header = next(rows, None) or ()
            names = [
                str(value) if value not in (None, "") else f"Kolom {index + 1}"
                for index, value in enumerate(header)
            ]
            for count, row in enumerate(rows):
                if count >= MAX_ROWS:
                    break
                cells = [
                    f"{name}: {value}"
                    for name, value in zip(names, row, strict=False)
                    if value not in (None, "")
                ]
                if cells:
                    yield f"{sheet.title}. " + "; ".join(cells) + "."
    finally:
        workbook.close()


def _read_txt(path: Path) -> Iterator[str]:
    yield from path.read_text("utf-8").split("\n\n")


READERS = {"PDF": _read_pdf, "DOCX": _read_docx, "XLSX": _read_xlsx, "TXT": _read_txt}


def main() -> None:
    file_type, path = sys.argv[1], Path(sys.argv[2])
    blocks, total = [], 0
    for block in READERS[file_type](path):
        text = " ".join(block.split())
        total += len(text)
        if total > MAX_CHARACTERS:
            sys.exit(TOO_LONG)
        if text:
            blocks.append(text)
    json.dump(blocks, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
