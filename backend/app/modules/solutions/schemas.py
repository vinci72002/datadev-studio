from datetime import datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StringConstraints, field_validator

from app.modules.projects.schemas import ProjectDelivery, ProjectName
from app.modules.requirements.schemas import AnalysisRead, Identifier, Statements, StrictModel, TableRef, Text
from app.modules.requirements.stage_2_schema import SourceField

ParameterText = Annotated[str, StringConstraints(max_length=200)]
GraphId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]


class SolutionEngines(StrictModel):
    compute_engine: ParameterText | None = None
    target_storage: ParameterText | None = None
    scheduler: ParameterText | None = None

    @field_validator("*")
    @classmethod
    def clean(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None


class SolutionParameters(SolutionEngines):
    constraints: Annotated[str, StringConstraints(max_length=2000)] | None = None


class SolutionOverview(StrictModel):
    background: Text | None
    objectives: Statements
    solution_summary: Text


class TechnologyChoice(StrictModel):
    component: Text
    technology: Text
    basis: Literal["known_environment", "ai_recommendation"] | None
    rationale: Text
    conditions: Statements


class FlowNode(StrictModel):
    id: GraphId
    label: Text
    description: Text


class ArchitectureNodeDraft(FlowNode):
    kind: Literal["source", "physical_table", "process"]
    table_name: Identifier | None


class ArchitectureNode(FlowNode):
    technical_name: Identifier


class FlowEdge(StrictModel):
    source: GraphId
    target: GraphId
    label: Text | None


class FlowGraph(StrictModel):
    nodes: list[FlowNode] = Field(min_length=1, max_length=16)
    edges: list[FlowEdge] = Field(max_length=28)


class ArchitectureFlowDraft(FlowGraph):
    nodes: list[ArchitectureNodeDraft] = Field(min_length=1, max_length=16)


class ArchitectureFlow(FlowGraph):
    nodes: list[ArchitectureNode] = Field(min_length=1, max_length=16)


class SourceInput(StrictModel):
    table: TableRef
    fields: list[Identifier] = Field(min_length=1, max_length=200)


class ArchitectureInputs(StrictModel):
    source_inputs: list[SourceInput] = Field(max_length=30)
    notes: Statements


class DataArchitectureDraft(ArchitectureInputs):
    flow: ArchitectureFlowDraft


class DataArchitecture(ArchitectureInputs):
    flow: ArchitectureFlow


class FieldCalculation(StrictModel):
    target_table: Identifier
    target_field: Identifier
    sources: list[SourceField] = Field(max_length=30)
    target_dependencies: list[Identifier] = Field(max_length=30)
    calculation: Text


class ProcessingScenario(StrictModel):
    mode: Literal["initialization", "routine", "historical_recompute"]
    status: Literal["proposed", "pending", "not_applicable"]
    design: Text
    conditions: Statements


class CommonProcessingMechanisms(StrictModel):
    write_strategy: Text | None
    transaction_boundary: Text | None
    idempotency: Text | None
    concurrency_control: Text | None
    failure_rollback: Text | None
    recovery: Text | None


class ProcessingDesign(StrictModel):
    field_calculations: list[FieldCalculation] = Field(max_length=150)
    scenarios: list[ProcessingScenario] = Field(min_length=1, max_length=3)
    common_mechanisms: CommonProcessingMechanisms


class PhysicalField(StrictModel):
    name: Identifier
    data_type: Text
    nullable: bool | None
    description: Text


class PhysicalIndex(StrictModel):
    name: Identifier
    fields: list[Identifier] = Field(min_length=1, max_length=30)
    purpose: Text


class PartitionDesign(StrictModel):
    fields: list[Identifier] = Field(min_length=1, max_length=30)
    strategy: Text


class PhysicalTable(StrictModel):
    name: Identifier
    role: Literal["target", "intermediate"]
    purpose: Text
    fields: list[PhysicalField] = Field(min_length=1, max_length=200)
    primary_key: list[Identifier] = Field(max_length=30)
    indexes: list[PhysicalIndex] = Field(max_length=20)
    partition: PartitionDesign | None


class OrchestrationTaskDraft(StrictModel):
    id: GraphId
    name: Text
    task_type: Text
    schedule: Text | None
    dependencies: list[GraphId] = Field(max_length=15)
    parameters: Statements


class OrchestrationTask(OrchestrationTaskDraft):
    execution_order: int = Field(ge=1, le=16)


class OrchestrationDraft(StrictModel):
    schedule: Text | None
    tasks: list[OrchestrationTaskDraft] = Field(min_length=1, max_length=16)


class OrchestrationDesign(StrictModel):
    flow: FlowGraph
    schedule: Text | None
    tasks: list[OrchestrationTask] = Field(max_length=16)


class QualityOperations(StrictModel):
    quality_checks: Statements
    reconciliation: Statements
    monitoring: Statements
    alerts: Statements
    recovery: Statements


TestCategory = Literal["normal", "boundary", "historical_change", "recovery"]


class AcceptanceScenario(StrictModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    name: Text
    category: TestCategory
    steps: Annotated[list[Text], Field(min_length=1, max_length=20)]
    expected_result: Text
    actual_result: Literal["pending"] = "pending"


class TestingAcceptance(StrictModel):
    environment: Text | None
    data_preparation: Statements
    scenarios: list[AcceptanceScenario] = Field(max_length=30)
    acceptance_criteria: Statements


class DeploymentRollback(StrictModel):
    prerequisites: Statements
    deployment_steps: Statements
    verification: Statements
    rollback_steps: Statements


RiskLevel = Literal["high", "medium", "low"]
AssumptionId = Annotated[str, StringConstraints(pattern=r"^A[0-9]{2}$")]


class DesignRiskDraft(StrictModel):
    open_question: Text
    adopted_approach: Text
    potential_impact: Text
    risk_level: RiskLevel


class DesignRisk(StrictModel):
    id: AssumptionId
    open_question: str
    adopted_approach: Text | None
    potential_impact: Text
    risk_level: RiskLevel | None


class SolutionSections(StrictModel):
    solution_overview: SolutionOverview
    technology_selection: list[TechnologyChoice] = Field(max_length=15)
    physical_data_models: list[PhysicalTable] = Field(max_length=30)
    processing_design: ProcessingDesign
    data_quality_and_operations: QualityOperations
    testing_and_acceptance: TestingAcceptance
    deployment_and_rollback: DeploymentRollback

class SolutionDraft(SolutionSections):
    data_architecture: DataArchitectureDraft
    orchestration_design: OrchestrationDraft
    assumptions_and_risks: list[DesignRiskDraft] = Field(max_length=40)


class SolutionResult(SolutionSections):
    data_architecture: DataArchitecture
    orchestration_design: OrchestrationDesign
    assumptions_and_risks: list[DesignRisk] = Field(max_length=40)


class SolutionDocumentInfo(ProjectDelivery):
    project_name: str
    title: str
    generated_at: datetime | None
    status: Literal["design_draft"] = "design_draft"
    engines: dict[Literal["compute_engine", "target_storage", "scheduler"], str | None]


class SolutionDocumentUpdate(ProjectDelivery):
    project_name: ProjectName
    engines: SolutionEngines = Field(default_factory=SolutionEngines)


class SolutionRead(AnalysisRead):
    document: SolutionDocumentInfo
    legacy: bool = False
    analyses_ready: bool
    parameters: SolutionParameters
    result: SolutionResult | None = None
