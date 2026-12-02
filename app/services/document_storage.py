"""Penyimpanan berkas. Nama di disk adalah UUID, sehingga tidak memuat masukan pengguna."""

import logging
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from app.core.config import get_settings
from app.core.exceptions import AppError

CHUNK_BYTES = 1024 * 1024

logger = logging.getLogger(__name__)


class FileTooLargeError(AppError):
    status_code = 413


def get_path(document_id: uuid.UUID) -> Path:
    return get_settings().document_storage_dir / str(document_id)


def _copy(source: BinaryIO, descriptor: int) -> int:
    size, limit = 0, get_settings().max_upload_bytes
    with os.fdopen(descriptor, "wb") as target:
        while chunk := source.read(CHUNK_BYTES):
            size += len(chunk)
            if size > limit:
                raise FileTooLargeError("Ukuran berkas terlalu besar.", "file")
            target.write(chunk)
        target.flush()
        os.fsync(target.fileno())
    return size


@contextmanager
def saved(source: BinaryIO, document_id: uuid.UUID) -> Iterator[int]:
    """Menyimpan berkas dan mengembalikan ukurannya. Berkas dibuang jika blok ini gagal."""
    path = get_path(document_id)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        yield _copy(source, descriptor)
    except BaseException:
        remove(document_id)
        raise


def remove(document_id: uuid.UUID) -> None:
    try:
        get_path(document_id).unlink(missing_ok=True)
    except OSError:
        logger.exception("Berkas %s gagal dihapus dari penyimpanan", document_id)
