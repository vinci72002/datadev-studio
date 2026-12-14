from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import DeepSeekSettings
from app.services.ai_execution.execution import execute

from .context import SourceContext, build_context, compact_stage_2_reference, current_fingerprint
from .models import AnalysisRun, Stage2Analysis, Stage3Analysis, Stage4Analysis
from .repository import STAGE_MODELS, AnalysisSnapshot, Stage, load_analysis
from .schemas import RunRead, Stage1Read, Stage1Result, as_utc
from .stage_2_schema import Stage2Read, Stage2Result
from .stage_2_validation import validate_stage_2
from .stage_3_schema import Stage3Read, Stage3Result
from .stage_3_validation import validate_stage_3
from .stage_4_schema import Stage4Read, Stage4Result
from .stage_4_validation import validate_stage_4

RUN_WINDOW = timedelta(seconds=120)
StageRead = Stage1Read | Stage2Read | Stage3Read | Stage4Read


@dataclass(frozen=True)
class StageDefinition:
    prompt: str
    result_schema: type[BaseModel]
    read_schema: type[StageRead]
    validate: Callable
    track_upstream_changes: bool = True


STAGES = (
    StageDefinition("stage_1_foundation.md", Stage1Result, Stage1Read, SourceContext.validate_result),
    StageDefinition("stage_2_modeling.md", Stage2Result, Stage2Read, validate_stage_2),
    StageDefinition("stage_3_processing.md", Stage3Result, Stage3Read, validate_stage_3),
    StageDefinition("stage_4_review.md", Stage4Result, Stage4Read, validate_stage_4, track_upstream_changes=False),
)


class AnalysisNotReady(Exception):
    pass


class PrerequisitesNotReady(Exception):
    pass


class AnalysisInProgress(Exception):
    pass


def expired(analysis: AnalysisRun, now: datetime) -> bool:
    return analysis.status == "running" and now - as_utc(analysis.started_at) >= RUN_WINDOW


def dependency_ids(run: AnalysisRun) -> tuple[UUID, ...]:
    if isinstance(run, Stage3Analysis):
        return run.stage_1_run_id, run.stage_2_run_id
    if isinstance(run, Stage2Analysis):
        return (run.stage_1_run_id,)
    return ()


def valid_runs(snapshot: AnalysisSnapshot, fingerprint: str | None) -> list[AnalysisRun]:
    completed: list[AnalysisRun] = []
    if fingerprint is None:
        return completed
    for run in snapshot.runs:
        if isinstance(run, Stage4Analysis):
            break
        if (
            run is None or run.status != "succeeded" or run.result is None
            or run.result_fingerprint != fingerprint
            or dependency_ids(run) != tuple(item.run_id for item in completed)
        ):
            break
        completed.append(run)
    return completed


def analysis_view(snapshot: AnalysisSnapshot, configured: bool, stage: Stage) -> StageRead:
    fingerprint = current_fingerprint(snapshot.sources)
    valid_count = len(valid_runs(snapshot, fingerprint))
    sources = snapshot.sources
    context = {
        "configured": configured,
        "has_document": bool(sources and sources.document_text),
        "has_metadata": bool(sources and sources.ddl_text),
    }
    if stage >= 2:
        context["stage_1_ready"] = valid_count >= 1
    if stage >= 3:
        context["stage_2_ready"] = valid_count >= 2
    if stage == 4:
        context["stage_3_ready"] = valid_count >= 3

    definition = STAGES[stage - 1]
    view = definition.read_schema(**context)
    analysis = snapshot.runs[stage - 1]
    if analysis is None:
        return view
    if analysis.result is not None:
        view.result = definition.result_schema.model_validate(analysis.result)
        view.result_model = analysis.result_model
        view.result_at = as_utc(analysis.result_at) if analysis.result_at else None
        view.stale = fingerprint != analysis.result_fingerprint or (
            definition.track_upstream_changes and valid_count < stage
        )
    interrupted = expired(analysis, datetime.now(timezone.utc))
    view.run = RunRead(
        status="failed" if interrupted else analysis.status,
        model=analysis.model,
        started_at=analysis.started_at,
        finished_at=analysis.finished_at,
        input_tokens=analysis.input_tokens,
        output_tokens=analysis.output_tokens,
        duration_ms=analysis.duration_ms,
        error="上次分析已超时或服务已重启，请重新分析。" if interrupted else analysis.error,
    )
    return view


def run_analysis(db: Session, project_id: UUID, settings: DeepSeekSettings, stage: Stage) -> StageRead:
    definition = STAGES[stage - 1]
    with db.begin():
        snapshot = load_analysis(db, project_id, stage, lock=True)
        context = build_context(snapshot.sources)
        if context is None:
            raise AnalysisNotReady
        upstream = valid_runs(snapshot, context.fingerprint)[:stage - 1]
        if len(upstream) != stage - 1:
            raise PrerequisitesNotReady
        analysis = snapshot.runs[stage - 1]
        now = datetime.now(timezone.utc)
        if analysis and analysis.status == "running" and not expired(analysis, now):
            raise AnalysisInProgress

        run_id = uuid4()
        prior_ids = tuple(run.run_id for run in upstream)
        stage_2_reference = compact_stage_2_reference(upstream[1].result) if stage == 3 else None
        system, user = context.messages(definition.prompt, definition.result_schema, stage_2_reference)
        if analysis is None:
            analysis = STAGE_MODELS[stage - 1](project_id=project_id)
            db.add(analysis)
        if isinstance(analysis, (Stage2Analysis, Stage3Analysis)):
            analysis.stage_1_run_id = prior_ids[0]
        if isinstance(analysis, Stage3Analysis):
            analysis.stage_2_run_id = prior_ids[1]
        analysis.run_id = run_id
        analysis.model = settings.model
        analysis.status = "running"
        analysis.started_at = now
        analysis.finished_at = None
        analysis.duration_ms = None
        analysis.input_tokens = None
        analysis.output_tokens = None
        analysis.error = None
        analysis.result = None
        analysis.result_fingerprint = None
        analysis.result_at = None
        analysis.result_model = None

    outcome = execute(
        settings.model, settings.api_key.get_secret_value().strip(), system, user,
        definition.result_schema, lambda result: definition.validate(context, result), stage=stage,
    )
    with db.begin():
        snapshot = load_analysis(db, project_id, stage, lock=True)
        analysis = snapshot.runs[stage - 1]
        if analysis is None or analysis.run_id != run_id:
            return analysis_view(snapshot, settings.configured, stage)

        analysis.finished_at = datetime.now(timezone.utc)
        analysis.duration_ms = outcome.duration_ms
        analysis.input_tokens = outcome.input_tokens
        analysis.output_tokens = outcome.output_tokens
        analysis.error = outcome.error
        fingerprint = current_fingerprint(snapshot.sources)
        if fingerprint != context.fingerprint:
            analysis.error = "分析期间需求文档或数据库元数据已更新，请重新分析。"
        elif definition.track_upstream_changes and (
            tuple(run.run_id for run in valid_runs(snapshot, fingerprint)[:stage - 1]) != prior_ids
        ):
            upstream_label = "Stage 1" if stage == 2 else "Stage 1 或 Stage 2"
            analysis.error = f"分析期间 {upstream_label} 结果已更新，请重新运行 Stage {stage}。"

        if analysis.error or outcome.result is None:
            analysis.status = "failed"
        else:
            analysis.status = "succeeded"
            analysis.result = outcome.result.model_dump(mode="json")
            analysis.result_fingerprint = context.fingerprint
            analysis.result_model = settings.model
            analysis.result_at = analysis.finished_at
        return analysis_view(snapshot, settings.configured, stage)
