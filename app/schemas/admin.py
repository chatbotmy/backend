"""Bentuk request dan response administrasi, mengikuti store admin di frontend."""

from typing import Literal

from app.models import DocumentClassification
from app.schemas.auth import CamelModel

Level = Literal["Low", "Medium", "High", "Critical"]


class ClassificationItem(CamelModel):
    classification_id: int
    name: str
    level: Level

    @classmethod
    def from_rows(cls, rows: list[DocumentClassification]) -> "list[ClassificationItem]":
        return [
            cls(classification_id=row.classification_id, name=row.name, level=row.level.title())
            for row in sorted(rows, key=lambda row: row.classification_id)
        ]


class ClassificationResponse(ClassificationItem):
    description: str | None
    document_count: int

    @classmethod
    def from_row(cls, row: DocumentClassification, document_count: int) -> "ClassificationResponse":
        return cls(
            classification_id=row.classification_id,
            name=row.name,
            level=row.level.title(),
            description=row.description,
            document_count=document_count,
        )
