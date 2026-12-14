import json
import re
from collections import Counter
from difflib import unified_diff
from typing import Annotated, Literal

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .run_redaction import redact_parameters

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
Level = Literal["LOW", "MEDIUM", "HIGH"]
Scalar = str | int | float | bool | None
FAILED_STATES = {"FAILURE", "DISPATCH_FAILED", "FAILED", "TIMEOUT"}
SUCCESS_STATES = {"SUCCESS", "FORCED_SUCCESS"}
QUALITY_FAILURE = re.compile(
    r"(?:\b(?:dq|data[ _-]quality|quality[ _-]check|reconciliation)"
    r"(?:[ _-](?:check|assertion|rule|validation))?[ \t]*(?:[:=][ \t]*)?"
    r"\b(?:failed|failure|fail|mismatch|violated)\b(?![ \t]+(?:count|rate|total)\b))|"
    r"(?:数据质量|质量校验|对账)[ ：:、\w]{0,18}(?:失败|不通过|不一致)", re.I,
)
FAILURE_SIGNAL = re.compile(r"\b(?:ERROR|FATAL|[A-Za-z]*Exception|deadlock|permission denied)\b|异常|失败", re.I)
PROTECTED_PARAMETER = re.compile(
    r"date|time[_-]?zone|timezone|window|period|partition|watermark|metric|stat(?:istic|_date)|"
    r"dt$|ds$|口径|日期|时间窗|分区|指标", re.I,
)
DESTRUCTIVE = re.compile(r"\b(?:delete|truncate|drop|purge|remove)\b|(?:^|[\s;&|])rm[ \t]+|删除|清空", re.I)
NO_PERMISSION = "当前诊断模块没有经过审核的自动执行权限。"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Diagnosis(StrictModel):
    status: Literal["NO_FAULT", "FAULT_CONFIRMED", "SUSPECTED_FAULT", "INSUFFICIENT_EVIDENCE"]
    summary: ShortText
    fault_category: Literal["NONE", "SQL_PARAMETER", "SQL_EXECUTION", "CONFIGURATION", "PERMISSION",
                            "INFRASTRUCTURE", "DATA_QUALITY", "UNKNOWN"]
    root_cause: ShortText | None
    confidence: Level
    evidence: list[Annotated[int, Field(strict=True, ge=1)]] = Field(max_length=3)


class Change(StrictModel):
    kind: Literal["code", "config"]
    field: ShortText
    before: Scalar
    after: Scalar


class ManualStep(StrictModel):
    operation_path: ShortText
    field: ShortText
    value: ShortText | None
    action: ShortText
    prerequisite: ShortText | None


class Repair(StrictModel):
    changes: list[Change] = Field(max_length=12)
    manual_steps: list[ManualStep] = Field(max_length=12)


class Verification(StrictModel):
    operation: ShortText
    expected_result: ShortText


class DiagnosisResult(StrictModel):
    diagnosis: Diagnosis
    repair: Repair
    verification: list[Verification] = Field(max_length=3)


def protected_change(change: dict) -> str | None:
    field, before, after = (change[key] for key in ("field", "before", "after"))
    if change["kind"] == "config":
        parameter = field.rsplit(".", 1)[-1]
        if field.startswith(("globalParams.", "localParams.")) or PROTECTED_PARAMETER.search(parameter):
            return "业务参数或统计日期的修改需人工审核。"
        return None

    if DESTRUCTIVE.search(before) or DESTRUCTIVE.search(after):
        return "代码涉及删除数据或删除对象，已拦截补丁。"
    if field != "sql":
        return "无法证明脚本修改不影响业务数据，需人工审核。"
    try:
        original, modified = (parse(text) for text in (before, after))
    except SqlglotError:
        return "无法核验 SQL 修改是否影响统计日期或业务口径，已拦截补丁。"
    if any(node is None or isinstance(node, (exp.Command, exp.Delete, exp.Drop, exp.TruncateTable))
           for node in (*original, *modified)):
        return "无法安全核验 SQL 操作类型，已拦截补丁。"
    # Only syntactic changes with the same parsed meaning qualify for a machine patch.
    if original != modified:
        return "SQL 修改可能改变统计日期、计算口径或写入范围，已拦截补丁。"
    return None


def checked_changes(changes: list[dict], context: dict) -> tuple[list[dict], list[str], list[str]]:
    reviewed, rejected, protected = [], [], []
    current = context.get("current_definition")
    if not changes:
        return reviewed, rejected, protected
    if not current or not context.get("current_task_version") or not context.get("capabilities"):
        return reviewed, ["缺少可核对的当前任务定义、版本或平台能力。"], protected
    fields = context["capabilities"]["supported_changes"]
    counts = Counter(change["field"] for change in changes)
    for change in changes:
        kind, field, before, after = (change[key] for key in ("kind", "field", "before", "after"))
        if type(before) is type(after) and before == after:
            continue
        source = current["definition_code" if kind == "code" else "baseline"]
        if field in source and type(after) is type(source[field]) and source[field] == after:
            continue  # Later task versions may already contain the proposed fix.
        if (counts[field] != 1 or field not in source or type(before) is not type(source[field])
                or source[field] != before or "[已脱敏]" in str(before) or "[已脱敏]" in str(after)
                or (kind == "code" and (not isinstance(before, str) or not isinstance(after, str)))):
            rejected.append(f"{field} 的修改前值、目标字段或类型与当前任务定义不符。")
            continue
        risk = protected_change(change)
        if risk:
            protected.append(risk)
            continue
        if kind == "config":
            rule = fields.get(field, {})
            allowed = ("enum" in rule and after in rule["enum"]) or (
                rule.get("type") == "integer" and type(after) is int and rule["minimum"] <= after <= 2**31 - 1
            )
            if not allowed:
                rejected.append(f"{field} 的字段、目标类型或枚举未经当前平台版本验证。")
                continue
        if kind == "code":
            change["diff"] = list(unified_diff(before.splitlines(), after.splitlines(), "修改前", "修改后", lineterm=""))
        reviewed.append(change)

    proposed = {change["field"]: change["after"] for change in reviewed if change["kind"] == "config"}
    final = {**current["baseline"], **proposed}
    timeout_fields = {"task.timeoutFlag", "task.timeout", "task.timeoutNotifyStrategy"}
    retry_fields = {"task.failRetryTimes", "task.failRetryInterval"}
    if timeout_fields & proposed.keys() and final.get("task.timeoutFlag") == "OPEN":
        duration = final.get("task.timeout")
        strategy = final.get("task.timeoutNotifyStrategy")
        if type(duration) is not int or duration <= 0 or strategy not in fields["task.timeoutNotifyStrategy"]["enum"]:
            rejected.append("开启超时需要同时核对正数超时时间和合法超时策略。")
    if retry_fields & proposed.keys() and (final.get("task.failRetryTimes") or 0) > 0:
        interval = final.get("task.failRetryInterval")
        if type(interval) is not int or interval <= 0:
            rejected.append("启用重试需要同时设置正数重试间隔。")
    return reviewed, rejected, protected


def task_location(context: dict, field: str) -> str:
    workflow = context.get("workflow") or {}
    task = context.get("task") or {}
    area = ("自定义参数" if field.startswith("localParams.") else "工作流全局参数" if field.startswith("globalParams.")
            else "SQL 编辑器" if field == "sql" else "脚本编辑器" if field == "rawScript" else "任务配置")
    return (f"DolphinScheduler → 工作流 {workflow.get('name') or workflow.get('code') or '当前实例所属工作流'}"
            f" → 任务 {task.get('name') or task.get('code') or '当前节点'} → {area}")


def safe_prerequisite(text: str | None) -> str | None:
    if text and (DESTRUCTIVE.search(text) or re.search(
        r"上线|生产.*重跑|跳过.*审核|execute\s|\b(?:insert|update|alter)\b", text, re.I,
    )):
        return "确认数据影响范围并取得负责人批准，先在隔离环境核验。"
    return text


def manual_preview(steps: list[dict], changes: list[dict], context: dict) -> tuple[list[dict], bool]:
    by_field = {step["field"]: step for step in steps}
    by_change = {change["field"]: change for change in changes}
    if len(by_field) != len(steps) or by_field.keys() != by_change.keys():
        return [], False
    preview = []
    for field, change in by_change.items():
        value = change["after"]
        display = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        step = by_field[field]
        if step["value"] not in {"@after", display}:
            return [], False
        preview.append({"operation_path": task_location(context, field), "field": field,
                        "value": "见修改预览" if change["kind"] == "code" else display,
                        "action": "核对当前定义后，按修改预览一起更新关联字段。",
                        "prerequisite": safe_prerequisite(step.get("prerequisite"))})
    return preview, True


def conditional_manual(steps: list[dict], proposed: list[dict], context: dict) -> list[dict]:
    current = context.get("current_definition") or {}
    fields = (context.get("capabilities") or {}).get("supported_changes", {})
    changes = {change["field"]: change for change in proposed}
    preview = []
    for step in steps:
        field = step["field"]
        relevant = field in fields or field in current.get("baseline", {}) or field in {"sql", "rawScript"} or bool(
            re.fullmatch(r"(?:localParams|globalParams)\.[\w-]+", field)
        )
        if not relevant:
            continue
        change = changes.get(field, {})
        after = change.get("after")
        before = change.get("before")
        value = None
        action = "核对本次失败使用的值和当前任务定义；确认来源及合法取值后，在该配置区域补齐或更正。"
        prerequisite = step.get("prerequisite") or "确认当前任务版本、字段取值和配套变更，再由工程师应用。"
        if (field == "sql" and isinstance(before, str) and isinstance(after, str)
                and not any(DESTRUCTIVE.search(text) or "[已脱敏]" in text for text in (before, after))):
            value = after
            action = "在隔离环境对照拟议 SQL，确认参数替换和原有业务口径后再人工修改。"
        elif field in fields and change:
            rule = fields[field]
            if ("enum" in rule and after in rule["enum"]) or (
                rule.get("type") == "integer" and type(after) is int and rule["minimum"] <= after <= 2**31 - 1
            ):
                value = str(after)
                action = "核对当前值及关联字段后，将此值作为人工修复候选。"
        elif field.startswith(("localParams.", "globalParams.")):
            action = "比对异常日志里的参数名与实际运行参数，确认参数来源和取值后，再在对应区域配置。"
        prerequisite = safe_prerequisite(prerequisite)
        preview.append({"operation_path": task_location(context, field), "field": field,
                        "value": value, "action": action, "prerequisite": prerequisite})
    if not preview:
        preview.append({"operation_path": task_location(context, "sql"), "field": "SQL 与任务参数",
                        "value": None,
                        "action": "定位证据行对应的 SQL 或参数，核对历史定义与当前值，再在隔离环境验证修复。",
                        "prerequisite": "取得失败运行的执行语句和参数解析结果，确认目标字段及正确取值。"})
    return preview


def evidence_line_numbers(diagnosis: Diagnosis) -> list[int]:
    return sorted(set(diagnosis.evidence))


def verified_normal(lines: list[str], context: dict) -> bool:
    execution = context.get("task_execution", {})
    return bool(execution.get("verified") and execution.get("state") == "SUCCESS"
                and not any(QUALITY_FAILURE.search(line) for line in lines))


def normal_result() -> dict:
    return {
        "diagnosis": {
            "status": "NO_FAULT", "summary": "DolphinScheduler 确认任务执行成功。业务数据质量未单独验证。",
            "fault_category": "NONE", "root_cause": None, "confidence": "HIGH", "evidence": [],
        },
        "repair": {"changes": [], "manual_steps": [], "patches": [], "conditions": []},
        "verification": [],
    }


def build_result(model_result: DiagnosisResult, lines: list[str], context: dict, key: str) -> dict:
    result = redact_parameters(model_result.model_dump(), key)
    diagnosis, repair = result["diagnosis"], result["repair"]
    citations = {number: lines[number - 1] for number in evidence_line_numbers(model_result.diagnosis)}
    execution = context.get("task_execution", {})
    state = execution.get("state") if execution.get("verified") else None
    quality_evidence = {number: line for number, line in citations.items() if QUALITY_FAILURE.search(line)}
    error_evidence = {number: line for number, line in citations.items() if FAILURE_SIGNAL.search(line)}

    if verified_normal(lines, context):
        return normal_result()

    conditions = []
    if state in SUCCESS_STATES and quality_evidence and diagnosis["status"] in {"FAULT_CONFIRMED", "SUSPECTED_FAULT"}:
        diagnosis.update(status="SUSPECTED_FAULT", summary="任务已执行，但日志记录了数据质量异常。",
                         fault_category="DATA_QUALITY", root_cause=None, confidence="LOW")
        citations = quality_evidence
    elif ((state in FAILED_STATES or state == "FORCED_SUCCESS") and error_evidence and diagnosis["status"] != "INSUFFICIENT_EVIDENCE"
          and diagnosis["confidence"] != "LOW" and diagnosis["root_cause"]):
        diagnosis["status"] = "FAULT_CONFIRMED"
        citations = error_evidence
    else:
        diagnosis.update(status="INSUFFICIENT_EVIDENCE", fault_category="UNKNOWN", root_cause=None, confidence="LOW")
        diagnosis["summary"] = ("海豚确认任务执行失败，现有日志不足以定位根因。"
                                if state in FAILED_STATES else
                                "任务被手动标记为强制成功，日志证据不足以判断实际执行结果。"
                                if state == "FORCED_SUCCESS" else "现有任务状态和日志不足以确认故障。")
        citations = quality_evidence or error_evidence
        conditions.append("需要核对海豚任务状态及直接支持根因的日志证据。")

    diagnosis["evidence"] = list(citations)
    verification_only = diagnosis["status"] != "FAULT_CONFIRMED"
    if verification_only:
        repair.update(changes=[], manual_steps=[])
        result["verification"] = [{
            "operation": "核对海豚任务实例状态、完整错误日志及已有质量校验明细。",
            "expected_result": "确认异常发生位置，并区分任务执行错误与业务数据异常。",
        }]
        conditions.append("现有证据仅支持核验，尚不足以安全修改代码或配置。")

    changes, rejected, protected = checked_changes(repair["changes"], context)
    # Already-applied values are removed together with their associated manual instructions.
    current = context.get("current_definition") or {}
    resolved = {
        change["field"] for change in repair["changes"]
        if (source := current.get("definition_code" if change["kind"] == "code" else "baseline", {}))
        and change["field"] in source and type(change["after"]) is type(source[change["field"]])
        and change["after"] == source[change["field"]]
    }
    if not repair["changes"]:
        updated_fields = {item["field"] for item in context.get("definition_differences", [])
                          if item["current_present"] and "[已脱敏]" not in str(item.get("current"))}
        resolved.update(step["field"] for step in repair["manual_steps"]
                        if step["value"] == "@current" and step["field"] in updated_fields)
    steps = [step for step in repair["manual_steps"] if step["field"] not in resolved]
    manual, consistent = manual_preview(steps, changes, context)
    if not consistent and not (rejected or protected or not repair["changes"]):
        rejected.append("人工步骤与修改字段或目标值不一致，不能生成机器补丁。")
    if rejected or protected or not consistent or (not changes and not resolved and not verification_only):
        retained = [change for change in repair["changes"] if change["field"] not in resolved]
        manual = conditional_manual(steps, retained, context)
        changes = []
    elif resolved and not changes:
        result["verification"] = [{
            "operation": "打开当前任务版本最近一次运行的原始日志，并核对与旧故障相同的 SQL 和参数。",
            "expected_result": "改动字段为目标值，原 SQL 或参数错误不再出现，任务实际执行成功。",
        }]

    if not result["verification"]:
        evidence_line = diagnosis["evidence"][0]
        result["verification"] = [{
            "operation": f"在海豚打开该任务的后续同参数运行日志，与本次第 {evidence_line} 行对照。",
            "expected_result": "同一错误不再出现，海豚记录的任务状态为实际执行成功。",
        }]

    current_version = context.get("current_task_version")
    failed_version = (context.get("task") or {}).get("version")
    if not current_version or not failed_version:
        conditions.append("尚未核实任务版本，修改前请在工作流定义中确认当前版本。")
        changes = []
    elif str(current_version) != str(failed_version):
        conditions.append("当前与故障时的版本不同，人工修改前须按当前定义重新核对原值。")
    repair.update(changes=changes, manual_steps=manual, conditions=list(dict.fromkeys(conditions + rejected + protected)))
    repair["patches"] = [
        {"op": "replace", **{field: change[field] for field in ("kind", "field", "before", "after")}}
        for change in changes
    ]
    result["_execution"] = {"auto_repair_eligible": False, "reason": NO_PERMISSION,
                            "version": current_version, "validation_issues": rejected + protected}
    return result


def normalize_history(saved: dict) -> dict:
    if "diagnosis" in saved:
        result = {field: saved[field] for field in ("diagnosis", "repair", "verification")}
        result["diagnosis"] = {"status": None, **saved["diagnosis"]}
        old_assessment = saved.get("assessment") or {}
        result["repair"] = {**saved["repair"], "conditions": saved["repair"].get("conditions", old_assessment.get("blockers", []))}
    else:
        items = saved.get("repair_items", [])
        steps = [step for item in items for step in item.get("steps", [])]
        changes = [patch for item in items for patch in item.get("patches", [])
                   if patch.get("before") != patch.get("after")]
        if not steps and saved.get("repair_suggestion"):
            steps.append({"operation_path": "", "field": "", "value": "", "action": saved["repair_suggestion"]})
        result = {
            "diagnosis": {field: saved.get(field) for field in (
                "summary", "fault_category", "root_cause", "confidence", "evidence",
            )},
            "repair": {"changes": changes, "patches": [], "manual_steps": steps, "conditions": saved.get("missing_information", [])},
            "verification": [{"operation": "", "expected_result": text} for text in saved.get("verification", [])],
        }
    evidence = []
    for citation in result["diagnosis"].get("evidence") or []:
        if type(citation) is int and citation > 0:
            evidence.append(citation)
        elif isinstance(citation, str) and (match := re.match(r"第\s*(\d+)\s*行", citation)):
            evidence.append(int(match[1]))
    result["diagnosis"]["evidence"] = list(dict.fromkeys(evidence))[:3]
    result["verification"] = result["verification"][:3]
    return result
