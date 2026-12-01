"""Tipe masukan yang dipakai bersama."""

import unicodedata
from typing import Annotated

from pydantic import AfterValidator, Field

REMOVED_CATEGORIES = {"Cc", "Cf", "Cs"}
MAX_INT = 2_147_483_647


def remove_hidden(value: str) -> str:
    """Membuang karakter kontrol dan tak terlihat, kecuali baris baru dan tab."""
    return "".join(
        char
        for char in value
        if char in "\n\t" or unicodedata.category(char) not in REMOVED_CATEGORIES
    ).strip()


def one_line(value: str) -> str:
    return " ".join(remove_hidden(value).split())


def empty_to_none(value: str | None) -> str | None:
    return value or None


def initials(name: str) -> str:
    return "".join(word[0] for word in name.split()[:2]).upper()


PathId = Annotated[int, Field(ge=1, le=MAX_INT)]
BodyId = Annotated[int, Field(strict=True, ge=1, le=MAX_INT)]
ClassificationIds = Annotated[list[BodyId], Field(max_length=100)]
Description = Annotated[
    Annotated[str, AfterValidator(remove_hidden), Field(max_length=500)] | None,
    AfterValidator(empty_to_none),
]
SearchText = Annotated[str, AfterValidator(one_line), Field(max_length=100)]
