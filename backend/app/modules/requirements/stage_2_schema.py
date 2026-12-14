from typing import Annotated, Literal

from pydantic import Field

from .schemas import AnalysisRead, Evidence, Identifier, Statements, StrictModel, TableRef, Text

References = Annotated[list[Evidence], Field(max_length=6)]
MappingType = Literal["DIRECT", "LOOKUP", "AGGREGATE", "DERIVED", "SYSTEM"]


class TargetField(StrictModel):
    name: Identifier
    data_type: Text | None
    nullable: bool | None
    meaning: Text | None
    specified: list[Literal["name", "data_type", "nullable", "meaning"]]
    evidence: References


class TargetTable(StrictModel):
    name: Identifier
    purpose: Text | None
    grain: Text | None
    unique_key: Annotated[list[Identifier], Field(min_length=1, max_length=50)] | None
    specified: list[Literal["name", "purpose", "grain", "unique_key"]]
    fields: list[TargetField] = Field(min_length=1, max_length=200)
    evidence: References


class TableRule(StrictModel):
    kind: Literal["filter", "join", "grouping", "other"]
    logic: Text
    evidence: References


class SourceField(StrictModel):
    table: TableRef
    field: Identifier


class FieldMapping(StrictModel):
    target_field: Identifier
    source_fields: list[SourceField] = Field(max_length=30)
    target_dependencies: list[Identifier] = Field(max_length=30)
    mapping_type: MappingType | None
    calculation: Text | None
    open_question: Text | None
    evidence: References


class TableMapping(StrictModel):
    target_table: Identifier
    table_rules: list[TableRule] = Field(max_length=50)
    field_mappings: list[FieldMapping] = Field(min_length=1, max_length=200)
    open_questions: Statements


class MappingAndCalculation(StrictModel):
    tables: list[TableMapping] = Field(max_length=30)
    open_questions: Statements


class Stage2Result(StrictModel):
    target_data_models: list[TargetTable] = Field(max_length=30)
    mapping_and_calculation: MappingAndCalculation


class Stage2Read(AnalysisRead):
    stage_1_ready: bool
    result: Stage2Result | None = None
