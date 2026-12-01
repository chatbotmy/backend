"""Bentuk request dan response administrasi, mengikuti store admin di frontend."""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from app.models import ClassificationLevel, DocumentClassification
from app.schemas.auth import CamelModel
from app.schemas.common import Description, one_line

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


class ClassificationRequest(CamelModel):
    name: Annotated[str, AfterValidator(one_line), Field(min_length=1, max_length=50)]
    description: Description = None
    level: Level = "Medium"

    def get_level(self) -> ClassificationLevel:
        return ClassificationLevel(self.level.upper())
