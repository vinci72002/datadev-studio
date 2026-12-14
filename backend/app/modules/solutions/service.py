from datetime import datetime, timezone
from functools import partial
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.config import DeepSeekSettings
from app.integrations.llm import deepseek
from app.modules.projects.models import Project
from app.modules.projects.schemas import ProjectDelivery
from app.modules.requirements.context import build_context, current_fingerprint
from app.modules.requirements.repository import AnalysisSnapshot, load_analysis
from app.modules.requirements.schemas import RunRead, as_utc
from app.modules.requirements.service import AnalysisInProgress, PrerequisitesNotReady, expired
from app.services.ai_execution.execution import execute

from .compatibility import read_saved_result
from .context import current_run_ids, solution_fingerprint, solution_messages
from .models import ProjectSolution
from .schemas import (
    SolutionDocumentInfo, SolutionDocumentUpdate, SolutionDraft, SolutionParameters,
    SolutionRead, SolutionResult,
)
from .validation import assemble_solution, validate_solution


ENGINE_COMPONENTS = {
    "target_storage": {"存储引擎", "目标存储", "目标数据库", "存储", "目标存储引擎"},
    "compute_engine": {"计算引擎", "计算", "处理引擎", "数据计算", "计算与处理"},
    "scheduler": {"调度引擎", "调度平台", "任务调度", "调度", "任务调度平台", "调度与编排", "调度工具"},
}


def document_engines(
    result: SolutionResult | None, parameters: SolutionParameters, stale: bool,
) -> dict[str, str | None]:
    selected = {item.component: item.technology for item in result.technology_selection} if result else {}
    engines = {}
    for field, aliases in ENGINE_COMPONENTS.items():
        adopted = next((technology for component, technology in selected.items() if component in aliases), None)
        if adopted is None and field in ("target_storage", "compute_engine"):
            adopted = selected.get("计算与存储引擎")
        requested = getattr(parameters, field)
        engines[field] = (requested or adopted) if stale else (adopted or requested)
    return engines


def solution_view(
    project: Project, snapshot: AnalysisSnapshot, solution: ProjectSolution | None, configured: bool,
) -> SolutionRead:
    source = current_fingerprint(snapshot.sources)
    run_ids = current_run_ids(snapshot, source)
    parameters = SolutionParameters.model_validate(solution.parameters) if solution else SolutionParameters()
    sources = snapshot.sources
    result_at = as_utc(solution.result_at) if solution and solution.result_at else None
    document = SolutionDocumentInfo(
        **ProjectDelivery.model_validate(project).model_dump(),
        project_name=project.name, title=f"{project.name}技术方案", generated_at=result_at,
        engines=document_engines(None, parameters, False),
    )
    view = SolutionRead(
        document=document, analyses_ready=bool(run_ids), parameters=parameters, configured=configured,
        has_document=bool(sources and sources.document_text), has_metadata=bool(sources and sources.ddl_text),
    )
    if solution is None:
        return view
    if solution.result is not None:
        view.legacy = isinstance(solution.result["processing_design"], list)
        view.result = read_saved_result(solution.result)
        view.result_model = solution.result_model
        view.result_at = result_at
        view.stale = not source or not run_ids or solution.result_fingerprint != solution_fingerprint(
            source, run_ids, parameters,
        )
        document.engines = document_engines(view.result, parameters, view.stale)
    if solution.status is not None:
        interrupted = expired(solution, datetime.now(timezone.utc))
        view.run = RunRead(
            status="failed" if interrupted else solution.status,
            model=solution.model,
            started_at=solution.started_at,
            finished_at=solution.finished_at,
            input_tokens=solution.input_tokens,
            output_tokens=solution.output_tokens,
            duration_ms=solution.duration_ms,
            error="上次生成已超时或服务已重启，请重新生成。" if interrupted else solution.error,
        )
    return view


def read_solution(db: Session, project_id: UUID, configured: bool) -> SolutionRead:
    snapshot = load_analysis(db, project_id, 4)
    return solution_view(db.get(Project, project_id), snapshot, db.get(ProjectSolution, project_id), configured)


def write_parameters(
    db: Session, project_id: UUID, parameters: SolutionParameters, configured: bool,
) -> SolutionRead:
    with db.begin():
        snapshot = load_analysis(db, project_id, 4, lock=True)
        solution = db.get(ProjectSolution, project_id)
        if solution is None:
            solution = ProjectSolution(project_id=project_id)
            db.add(solution)
        solution.parameters = parameters.model_dump()
        return solution_view(db.get(Project, project_id), snapshot, solution, configured)


def write_document(
    db: Session, project_id: UUID, body: SolutionDocumentUpdate, configured: bool,
) -> SolutionRead:
    with db.begin():
        snapshot = load_analysis(db, project_id, 4, lock=True)
        project = db.get(Project, project_id)
        project.name = body.project_name
        for field, value in body.model_dump(exclude={"project_name", "engines"}).items():
            setattr(project, field, value)
        solution = db.get(ProjectSolution, project_id)
        if engine_updates := body.engines.model_dump(exclude_unset=True):
            if solution is None:
                solution = ProjectSolution(project_id=project_id, parameters={})
                db.add(solution)
            solution.parameters = SolutionParameters.model_validate({
                **solution.parameters, **engine_updates,
            }).model_dump()
        return solution_view(project, snapshot, solution, configured)


def generate_solution(
    db: Session, project_id: UUID, settings: DeepSeekSettings, parameters: SolutionParameters | None,
) -> SolutionRead:
    with db.begin():
        snapshot = load_analysis(db, project_id, 4, lock=True)
        context = build_context(snapshot.sources)
        run_ids = current_run_ids(snapshot, context.fingerprint if context else None)
        if context is None or not run_ids:
            raise PrerequisitesNotReady

        solution = db.get(ProjectSolution, project_id)
        now = datetime.now(timezone.utc)
        if solution and solution.status == "running" and not expired(solution, now):
            raise AnalysisInProgress
        if parameters is None:
            parameters = SolutionParameters.model_validate(solution.parameters) if solution else SolutionParameters()
        if solution is None:
            solution = ProjectSolution(project_id=project_id)
            db.add(solution)

        fingerprint = solution_fingerprint(context.fingerprint, run_ids, parameters)
        system, user = solution_messages(context, snapshot, parameters)
        run_id = uuid4()
        solution.parameters = parameters.model_dump()
        solution.run_id = run_id
        solution.status = "running"
        solution.model = settings.model
        solution.started_at = now
        solution.finished_at = None
        solution.input_tokens = None
        solution.output_tokens = None
        solution.duration_ms = None
        solution.error = None

    generated: SolutionResult | None = None

    def validate_draft(draft: SolutionDraft) -> None:
        nonlocal generated
        candidate = assemble_solution(draft)
        validate_solution(context, candidate)
        generated = candidate

    outcome = execute(
        settings.model, settings.api_key.get_secret_value().strip(), system, user, SolutionDraft,
        validate_draft, result_label="技术方案",
        complete=partial(deepseek.complete_structured,
                         schema=SolutionDraft.model_json_schema(mode="serialization"),
                         function_name="generate_solution"),
    )
    with db.begin():
        snapshot = load_analysis(db, project_id, 4, lock=True)
        solution = db.get(ProjectSolution, project_id)
        if solution is None or solution.run_id != run_id:
            return solution_view(db.get(Project, project_id), snapshot, solution, settings.configured)

        solution.finished_at = datetime.now(timezone.utc)
        solution.input_tokens = outcome.input_tokens
        solution.output_tokens = outcome.output_tokens
        solution.duration_ms = outcome.duration_ms
        solution.error = outcome.error
        current_source = current_fingerprint(snapshot.sources)
        current_ids = current_run_ids(snapshot, current_source)
        current_parameters = SolutionParameters.model_validate(solution.parameters)
        if not current_source or not current_ids or solution_fingerprint(
            current_source, current_ids, current_parameters,
        ) != fingerprint:
            solution.error = "生成期间需求、分析结果或技术参数已更新，请重新生成。"

        if solution.error or generated is None:
            solution.status = "failed"
        else:
            solution.status = "succeeded"
            solution.result = generated.model_dump(mode="json")
            solution.result_fingerprint = fingerprint
            solution.result_at = solution.finished_at
            solution.result_model = settings.model
        return solution_view(db.get(Project, project_id), snapshot, solution, settings.configured)
