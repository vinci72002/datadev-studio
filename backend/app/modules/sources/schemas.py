from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TEXT_LENGTH = 250_000
Dialect = Literal["postgres", "mysql"]


class SourceText(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    filename: str | None = Field(default=None, max_length=255)

    @field_validator("text")
    @classmethod
    def validate_text(cls, text: str) -> str:
        if not text.strip() or "\x00" in text:
            raise ValueError("Text must be nonblank and must not contain null characters")
        return text


class DdlInput(SourceText):
    dialect: Dialect = "postgres"


class ColumnMetadata(BaseModel):
    name: str
    data_type: str
    primary_key: bool = False
    comment: str | None = None


class TableMetadata(BaseModel):
    name: str
    schema_name: str | None = None
    database_name: str | None = None
    columns: list[ColumnMetadata]


class DocumentRead(SourceText):
    updated_at: datetime


class MetadataRead(DdlInput):
    tables: list[TableMetadata]
    updated_at: datetime


class SourcesRead(BaseModel):
    document: DocumentRead | None = None
    metadata: MetadataRead | None = None


class DdlPreview(DdlInput):
    tables: list[TableMetadata]
