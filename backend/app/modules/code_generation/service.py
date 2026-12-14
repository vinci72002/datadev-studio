from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.config import DeepSeekSettings
from app.integrations.llm import deepseek
from app.modules.requirements.context import build_context
from app.modules.requirements.repository import load_analysis
from app.modules.requirements.schemas import RunRead
from app.modules.requirements.service import expired
from app.modules.solutions.compatibility import read_saved_result
from app.modules.solutions.context import current_run_ids, solution_fingerprint
from app.modules.solutions.models import ProjectSolution
from app.modules.solutions.schemas import DesignRisk, SolutionParameters
from app.services.ai_execution.execution import execute

from .artifacts import sync_readme
from .context import build_implementation_context, code_messages, implementation_fingerprint, implementation_inputs
from .models import ProjectCode
from .response import parse_code_response
from .review import review_delivery
from .schemas import CodeCandidate, CodeRead, CodeResult, FileUpdate, GenerateRequest, ModelCodeResponse


class CodeConflict(Exception):
    pass


class CodeFileNotFound(Exception):
    pass


@dataclass(frozen=True)
class CodeInputs:
    ready: bool
    has_sources: bool
    assumptions: list[DesignRisk]
    inputs: dict | None = None
    fingerprint: str | None = None


def load_inputs(
    db: Session, project_id: UUID, *, lock: bool = False, confirmed_decisions: list[str] | None = None,
) -> CodeInputs:
    snapshot = load_analysis(db, project_id, 4, lock=lock)
    sources = build_context(snapshot.sources)
    solution = db.get(ProjectSolution, project_id)
    if sources is None or solution is None or solution.result is None:
        return CodeInputs(False, sources is not None, [])

    result = read_saved_result(solution.result)
    parameters = SolutionParameters.model_validate(solution.parameters)
    run_ids = current_run_ids(snapshot, sources.fingerprint)
    ready = bool(run_ids) and solution.result_fingerprint == solution_fingerprint(
        sources.fingerprint, run_ids, parameters,
    )
    if confirmed_decisions is None:
        code = db.get(ProjectCode, project_id)
        confirmed_decisions = (code.confirmed_decisions or []) if code else []
    inputs = implementation_inputs(sources, build_implementation_context(result, parameters), tuple(confirmed_decisions))
    metadata = inputs["database_metadata"]
    # Keep existing delivery fingerprints comparable while changing DDL representation for AI.
    fingerprint_inputs = {**inputs, "database_metadata": {
        "ddl": sources.ddl, "dialect": metadata["dialect"], "tables": metadata["tables"],
    }}
    fingerprint = implementation_fingerprint({"inputs": fingerprint_inputs, "parameters": parameters.model_dump()})
    return CodeInputs(ready, True, result.assumptions_and_risks, inputs, fingerprint)


def code_view(state: CodeInputs, code: ProjectCode | None, configured: bool) -> CodeRead:
    view = CodeRead(
        configured=configured, solution_ready=state.ready, design_assumptions=state.assumptions,
        has_document=state.has_sources, has_metadata=state.has_sources,
    )
    if code is None:
        return view
    if code.result is not None:
        view.result = CodeResult.model_validate(code.result)
        view.result_at = code.result_at
        view.result_model = code.result_model
        view.revision = code.revision
        view.edited = code.edited
        view.design_assumptions = [DesignRisk.model_validate(item) for item in (code.design_assumptions or [])]
        view.file_count = len(view.result.files)
        if state.inputs:
            view.review_findings = review_delivery(view.result, state.inputs)
        view.stale = code.result_fingerprint != state.fingerprint
    view.generation_metadata = code.generation_metadata
    view.confirmed_decisions = code.confirmed_decisions or []
    if view.result is not None:
        view.delivery_status = ("stale" if view.stale or not state.ready else
                                "blocked" if any(item.blocking for item in view.review_findings) else "ready")
    if code.candidate is not None:
        view.candidate = CodeCandidate.model_validate(code.candidate)
        view.candidate_stale = not state.ready or view.candidate.fingerprint != state.fingerprint
        if state.inputs:
            view.candidate_findings = review_delivery(view.candidate.result, state.inputs)
        view.review_status = ("stale" if view.candidate_stale else
                              "blocked" if any(item.blocking for item in view.candidate_findings) else "passed")
    elif view.result is not None:
        view.review_status = "passed" if view.delivery_status == "ready" else view.delivery_status
    interrupted = expired(code, datetime.now(timezone.utc))
    view.run = RunRead(
        status="failed" if interrupted else code.status, model=code.model, started_at=code.started_at,
        finished_at=code.finished_at, input_tokens=code.input_tokens, output_tokens=code.output_tokens,
        duration_ms=code.duration_ms, error="上次生成已超时，请重新生成。" if interrupted else code.error,
    )
    return view


def read_code(db: Session, project_id: UUID, configured: bool) -> CodeRead:
    state = load_inputs(db, project_id)
    return code_view(state, db.get(ProjectCode, project_id), configured)


def validate_package(result: CodeResult) -> None:
    if not result.files:
        issues = "；".join(result.unresolved_issues)
        raise ValueError(f"未生成可交付文件。{issues}")


def generate_code(
    db: Session, project_id: UUID, settings: DeepSeekSettings, request: GenerateRequest,
) -> CodeRead:
    with db.begin():
        state = load_inputs(db, project_id, lock=True, confirmed_decisions=request.confirmed_decisions)
        if not state.ready or state.inputs is None:
            raise CodeConflict("请先生成有效的技术方案。")
        code = db.get(ProjectCode, project_id)
        now = datetime.now(timezone.utc)
        if code and code.status == "running" and not expired(code, now):
            raise CodeConflict("代码正在生成，请稍后查看。")
        pending = CodeCandidate.model_validate(code.candidate) if code and code.candidate else None
        expected = pending.revision if pending else code.revision if code else None
        if code and (code.edited or (pending and pending.edited)) and (
            not request.overwrite_edits or request.expected_revision != expected
        ):
            raise CodeConflict("当前代码有已保存的人工修改，请刷新并确认覆盖后重新生成。")
        if code is None:
            code = ProjectCode(project_id=project_id, edited=False)
            db.add(code)
        run_id = uuid4()
        code.run_id = run_id
        code.model = settings.model
        code.status = "running"
        code.started_at = now
        code.finished_at = None
        code.input_tokens = code.output_tokens = code.duration_ms = None
        code.error = None
        code.confirmed_decisions = state.inputs["confirmed_decisions"]

        system, user, metadata = code_messages(state.inputs)
        code.generation_metadata = {**metadata, "input_fingerprint": state.fingerprint}
    outcome = execute(
        settings.model, settings.api_key.get_secret_value().strip(), system, user,
        CodeResult, validate_package, result_label="代码生成", parse_result=parse_code_response,
        complete=partial(
            deepseek.complete_structured, schema=ModelCodeResponse.model_json_schema(), function_name="generate_code",
        ),
    )
    with db.begin():
        latest = load_inputs(db, project_id, lock=True)
        code = db.get(ProjectCode, project_id)
        if code.run_id != run_id:
            return code_view(latest, code, settings.configured)
        code.finished_at = datetime.now(timezone.utc)
        code.input_tokens = outcome.input_tokens
        code.output_tokens = outcome.output_tokens
        code.duration_ms = outcome.duration_ms
        code.error = outcome.error
        if not latest.ready or state.fingerprint != latest.fingerprint:
            code.error = "生成期间需求、元数据或技术方案已更新，请重新生成。"
        if code.error or outcome.result is None:
            code.status = "failed"
        else:
            code.status = "succeeded"
            package = outcome.result
            sync_readme(package)
            candidate = CodeCandidate(result=package, revision=uuid4(), fingerprint=state.fingerprint, model=settings.model)
            if any(item.blocking for item in review_delivery(candidate.result, state.inputs)):
                code.candidate = candidate.model_dump(mode="json")
            else:
                promote(code, candidate, state)
        return code_view(latest, code, settings.configured)


def promote(code: ProjectCode, candidate: CodeCandidate, state: CodeInputs) -> None:
    code.result = candidate.result.model_dump(mode="json")
    code.result_fingerprint = candidate.fingerprint
    code.result_at = datetime.now(timezone.utc)
    code.result_model = candidate.model
    code.revision = candidate.revision
    code.edited = candidate.edited
    code.design_assumptions = [item.model_dump() for item in state.assumptions]
    code.candidate = None


def update_file(db: Session, project_id: UUID, update: FileUpdate, configured: bool) -> CodeRead:
    with db.begin():
        state = load_inputs(db, project_id, lock=True)
        code = db.get(ProjectCode, project_id)
        if code is None:
            raise CodeFileNotFound
        if code.status == "running" and not expired(code, datetime.now(timezone.utc)):
            raise CodeConflict("代码正在生成，请稍后保存。")
        candidate = CodeCandidate.model_validate(code.candidate) if code.candidate else None
        if candidate is None and code.result and code.revision == update.expected_revision:
            candidate = CodeCandidate(result=CodeResult.model_validate(code.result), revision=code.revision,
                                      fingerprint=code.result_fingerprint, model=code.result_model, edited=code.edited)
        if candidate is None or candidate.revision != update.expected_revision:
            raise CodeConflict("代码版本已更新或存在待处理候选，请刷新后再保存。")
        if not state.ready or candidate.fingerprint != state.fingerprint:
            raise CodeConflict("代码对应的输入已更新，请重新生成。")
        file = next((file for file in candidate.result.files if file.path == update.path), None)
        if file is None:
            raise CodeFileNotFound
        if file.content != update.content:
            file.content = update.content
            candidate.revision = uuid4()
            candidate.edited = True
        sync_readme(candidate.result)
        if any(item.blocking for item in review_delivery(candidate.result, state.inputs)):
            code.candidate = candidate.model_dump(mode="json")
        else:
            promote(code, candidate, state)
        return code_view(state, code, configured)
