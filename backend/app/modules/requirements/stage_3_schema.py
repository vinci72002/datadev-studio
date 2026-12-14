from typing import Annotated, Literal

from pydantic import Field

from .schemas import AnalysisRead, Evidence, StrictModel, Text

Basis = Literal["explicit", "suggestion", "pending"]
NonFunctionalCategory = Literal[
    "performance", "freshness", "volume_scalability", "reliability",
    "security", "retention", "monitoring", "cost",
]
References = Annotated[list[Evidence], Field(max_length=6)]


class ProcessingRequirement(StrictModel):
    topic: Literal[
        "full_load", "incremental", "reprocessing", "change_detection", "impact_scope",
        "schedule", "time_window", "dependencies", "idempotency", "late_data",
        "error_handling", "recovery",
    ]
    item: Text
    requirement: Text
    basis: Basis
    evidence: References


class QualityCheck(StrictModel):
    name: Text
    check_type: Literal["completeness", "uniqueness", "accuracy", "consistency", "anomaly", "idempotency"]
    check_object: Text
    rule: Text
    expected_result: Text
    basis: Basis
    evidence: References


class NonFunctionalRequirement(StrictModel):
    category: NonFunctionalCategory
    requirement: Text | None
    basis: Literal["explicit", "suggestion", "pending", "unspecified"]
    evidence: References


class Stage3Result(StrictModel):
    data_processing: list[ProcessingRequirement] = Field(min_length=1, max_length=50)
    quality_and_acceptance: list[QualityCheck] = Field(min_length=1, max_length=80)
    non_functional_requirements: list[NonFunctionalRequirement] = Field(min_length=8, max_length=40)


class Stage3Read(AnalysisRead):
    stage_1_ready: bool
    stage_2_ready: bool
    result: Stage3Result | None = None
