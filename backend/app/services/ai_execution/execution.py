import logging
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

from app.integrations.llm import deepseek

ResultModel = TypeVar("ResultModel", bound=BaseModel)
logger = logging.getLogger("uvicorn.error.ai_execution")


def structure_error(error: ValidationError, result_label: str) -> str:
    issues = []
    for issue in error.errors(include_input=False, include_context=False, include_url=False)[:8]:
        parts = issue["loc"]
        if issue["type"] == "extra_forbidden":
            parts = parts[:-1]
        location = ".".join(str(part) for part in parts) or "JSON 根对象"
        issues.append((location, issue["type"]))
    logger.warning("llm_schema_validation_failed schema=%s issues=%s", error.title, issues)
    location, kind = issues[0]
    messages = {
        "json_invalid": "响应不是有效的 JSON。",
        "missing": f"缺少必填字段 {location}。",
        "extra_forbidden": f"{location} 中存在额外字段。",
    }
    return f"模型输出与{result_label}结果结构不符。" + messages.get(kind, f"请检查字段 {location} 的格式。")


@dataclass(frozen=True)
class ExecutionResult(Generic[ResultModel]):
    result: ResultModel | None
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int
    error: str | None


def execute(
    model: str,
    api_key: str,
    system: str,
    user: str,
    schema: type[ResultModel],
    validate_evidence: Callable[[ResultModel], None],
    *,
    stage: int = 1,
    result_label: str | None = None,
    parse_result: Callable[[str], ResultModel] | None = None,
    complete: Callable[[str, str, str, str], deepseek.Completion] | None = None,
) -> ExecutionResult[ResultModel]:
    started = monotonic()
    response = None
    result = None
    error = None
    label = result_label or "分析"
    try:
        response = (complete or deepseek.complete)(model, api_key, system, user)
        if response.finish_reason == "length":
            raise ValueError(f"模型达到输出 Token 上限，{label}结果被截断。")
        if response.finish_reason == "content_filter":
            raise ValueError(f"模型响应被服务商内容过滤拦截，未生成{label}结果。")
        if response.finish_reason != "stop":
            raise ValueError(f"模型未正常完成{label}，请重试。")
        if not response.text or not response.text.strip():
            raise ValueError(f"模型已结束，但返回了空的{label}结果，请重试。")
        validated = (parse_result or schema.model_validate_json)(response.text)
        validate_evidence(validated)
        result = validated
    except ValidationError as exc:
        error = structure_error(exc, result_label or f" Stage {stage} ")
    except (deepseek.ProviderError, ValueError) as exc:
        error = str(exc)
    return ExecutionResult(
        result,
        response.input_tokens if response else None,
        response.output_tokens if response else None,
        round((monotonic() - started) * 1000),
        error,
    )
