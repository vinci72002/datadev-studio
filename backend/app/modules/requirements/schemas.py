from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=255)]
Statements = Annotated[list[Text], Field(max_length=50)]


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


UtcTime = Annotated[datetime, AfterValidator(as_utc)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Evidence(StrictModel):
    source: Literal["document", "ddl"]
    excerpt: Annotated[str, StringConstraints(min_length=1, max_length=1000)]


EvidenceList = Annotated[list[Evidence], Field(min_length=1, max_length=20)]


class BusinessOverview(StrictModel):
    background: Text | None
    objectives: Statements
    in_scope: Statements
    out_of_scope: Statements
    grain: Text | None
    evidence: EvidenceList
    assumptions: Statements
    open_questions: Statements


class TableRef(StrictModel):
    name: Identifier
    schema_name: Identifier | None
    database_name: Identifier | None


class SourceTable(StrictModel):
    table: TableRef
    purpose: Text | None
    fields: list[Identifier] = Field(max_length=200)
    primary_key: list[Identifier] = Field(max_length=50)
    evidence: EvidenceList


class ColumnPair(StrictModel):
    left_field: Identifier
    right_field: Identifier


class Relationship(StrictModel):
    left_table: TableRef
    right_table: TableRef
    column_pairs: list[ColumnPair] = Field(min_length=1, max_length=30)
    cardinality: Text | None
    basis: Literal["fact", "inference"]
    explanation: Text
    evidence: EvidenceList


class DataSources(StrictModel):
    tables: list[SourceTable] = Field(max_length=50)
    relationships: list[Relationship] = Field(max_length=50)
    dependencies: Statements
    assumptions: Statements
    open_questions: Statements


class Stage1Result(StrictModel):
    business_overview: BusinessOverview
    data_sources: DataSources


class RunRead(BaseModel):
    status: Literal["running", "succeeded", "failed"]
    model: str
    started_at: UtcTime
    finished_at: UtcTime | None
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int | None
    error: str | None


class AnalysisRead(BaseModel):
    result_model: str | None = None
    result_at: UtcTime | None = None
    stale: bool = False
    run: RunRead | None = None
    configured: bool
    has_document: bool
    has_metadata: bool


class Stage1Read(AnalysisRead):
    result: Stage1Result | None = None
