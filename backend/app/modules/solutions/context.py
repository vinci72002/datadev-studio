import hashlib
import json
from uuid import UUID

from app.integrations.platforms.technical_rules import platform_reference
from app.modules.requirements.context import PROMPTS, SourceContext, compact_stage_2_reference
from app.modules.requirements.repository import AnalysisSnapshot
from app.modules.requirements.service import valid_runs

from .schemas import SolutionParameters


def current_run_ids(snapshot: AnalysisSnapshot, fingerprint: str | None) -> tuple[UUID, ...]:
    completed = valid_runs(snapshot, fingerprint)
    review = snapshot.runs[3]
    if (
        len(completed) == 3 and review is not None and review.status == "succeeded"
        and review.result is not None and review.result_fingerprint == fingerprint
    ):
        return tuple(run.run_id for run in (*completed, review))
    return ()


def solution_fingerprint(source: str, run_ids: tuple[UUID, ...], parameters: SolutionParameters) -> str:
    data = [source, [str(run_id) for run_id in run_ids], parameters.model_dump()]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def without_evidence(value):
    if isinstance(value, list):
        return [without_evidence(item) for item in value]
    if isinstance(value, dict):
        return {key: without_evidence(item) for key, item in value.items() if key != "evidence"}
    return value


def solution_messages(
    context: SourceContext, snapshot: AnalysisSnapshot, parameters: SolutionParameters,
) -> tuple[str, str]:
    _, modeling, processing, review = snapshot.runs
    payload = {
        "document": context.document,
        "database_metadata": {
            "ddl": context.ddl,
            "dialect": context.dialect,
            "tables": [table.model_dump() for table in context.tables],
        },
        "confirmed_decisions": [],
        "stage_2_reference": compact_stage_2_reference(modeling.result),
        "stage_3_reference": without_evidence(processing.result),
        "stage_4_reference": without_evidence(review.result),
        "technical_parameters": parameters.model_dump(exclude_none=True),
        "platform_reference": platform_reference(parameters.model_dump(exclude_none=True), context.dialect),
    }
    system = (PROMPTS / "system.md").read_text(encoding="utf-8")
    prompt = (PROMPTS / "technical_solution.md").read_text(encoding="utf-8")
    inputs = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return system, f"{prompt}\n\n项目输入 JSON：\n{inputs}"
