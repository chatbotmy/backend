"""Mengubah pelanggaran constraint database menjadi galat yang dapat dijelaskan."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError


@contextmanager
def translate(db: Session, errors: Mapping[str, AppError]) -> Iterator[None]:
    """Perubahan data dilakukan di dalam blok ini, agar hanya blok ini yang dibatalkan."""
    try:
        with db.begin_nested():
            yield
    except IntegrityError as error:
        known = errors.get(error.orig.diag.constraint_name)
        if known is None:
            raise
        raise known from error
