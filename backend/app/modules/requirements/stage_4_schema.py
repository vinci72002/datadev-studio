from typing import Literal

from pydantic import Field

from .schemas import AnalysisRead, EvidenceList, StrictModel, Text


class RiskQuestion(StrictModel):
    title: Text
    type: Literal["REQUIREMENT_GAP", "RULE_CONFLICT", "DATA_FEASIBILITY", "DATA_RISK", "OPEN_QUESTION"]
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    affected_objects: list[Text] = Field(min_length=1, max_length=20)
    description: Text
    impact: Text
    recommendation: Text
    blocks_design: bool
    evidence: EvidenceList


class Stage4Result(StrictModel):
    risks_and_open_questions: list[RiskQuestion] = Field(max_length=60)


class Stage4Read(AnalysisRead):
    stage_1_ready: bool
    stage_2_ready: bool
    stage_3_ready: bool
    result: Stage4Result | None = None
