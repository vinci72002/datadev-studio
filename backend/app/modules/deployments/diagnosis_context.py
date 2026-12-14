import json
import os
from urllib.parse import urlsplit

from app.integrations.platforms.dolphinscheduler import validate_code
from app.integrations.platforms.technical_rules import DATABASE_REFERENCE, DOLPHINSCHEDULER_CAPABILITIES as CAPABILITIES
from .run_redaction import redact_line, redact_parameters, secret_values
from .run_router import client_for, log_attempt

TASK_FIELDS = ("name", "taskType", "workerGroup", "environmentCode", "failRetryTimes", "failRetryInterval",
               "timeout", "timeoutFlag", "timeoutNotifyStrategy", "taskPriority", "delayTime", "cpuQuota", "memoryMax")
PARAM_FIELDS = ("type", "datasource", "sqlType", "localParams", "preStatements", "postStatements")
CODE_FIELDS = ("sql", "rawScript")


def definition_values(definition: dict) -> dict:
    params = as_object(definition.get("taskParams"))
    baseline = {"task." + field: definition[field] for field in TASK_FIELDS
                if field not in {"name", "taskType"} and field in definition}
    baseline.update({"taskParams." + key: params[key] for key in ("type", "datasource", "sqlType") if key in params})
    for item in params.get("localParams") or []:
        if isinstance(item, dict) and isinstance(item.get("prop"), str) and "value" in item:
            baseline["localParams." + item["prop"]] = item["value"]
    return {"baseline": baseline, "definition_code": {
        key: params[key] for key in CODE_FIELDS if isinstance(params.get(key), str)
    }}


def definition_differences(historical: dict, current: dict) -> list[dict]:
    differences = []
    for section in ("baseline", "definition_code"):
        previous, latest = historical[section], current[section]
        for field in sorted(previous.keys() | latest.keys()):
            if field in previous and field in latest and type(previous[field]) is type(latest[field]) and previous[field] == latest[field]:
                continue
            item = {"section": section, "field": field, "historical_present": field in previous,
                    "current_present": field in latest}
            if field in previous:
                item["historical"] = previous[field]
            if field in latest:
                item["current"] = latest[field]
            differences.append(item)
    return differences


def as_object(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def task_definition(client, code: str, version: str) -> dict:
    path = f"projects/{client.project}/task-definition/{validate_code(code)}/versions"
    for page in range(1, 21):
        data = as_object(client.get(path, pageNo=page, pageSize=50))
        rows = data.get("totalList") or []
        match = next((item for item in rows if str(item.get("version")) == version
                      and str(item.get("code")) == code and str(item.get("projectCode")) == client.project), None)
        if match:
            return match
        if len(rows) < 50:
            break
    raise ValueError("未找到失败实例对应的历史任务定义版本。")


def diagnosis_context(db, plan, run_id: int, task_run, provider_key: str) -> dict:
    missing = []
    context = {"missing": missing, "baseline": {}, "execution_code": {}, "task_execution": {"verified": False, "state": None}}
    try:
        client = client_for(db, plan)
        run = client.run(run_id)
        task = next((item for item in client.tasks(run_id) if item.get("id") == task_run.id), None)
        if not task:
            raise ValueError("海豚未返回对应的任务实例。")
    except (ValueError, KeyError, IndexError, TypeError):
        missing.append("海豚未返回此运行的版本化任务定义、执行代码及实际参数。")
        return context

    code = str(task.get("taskCode") or "")
    version = str(task.get("taskDefinitionVersion") or "")
    context["workflow"] = {"code": client.workflow, "version": run.get("workflowDefinitionVersion"),
                           "name": (plan.dolphinscheduler_submission or {}).get("workflow_name")}
    context["task"] = {"code": code, "version": version, "name": task.get("name"), "type": task.get("taskType")}
    versions = as_object(os.getenv("DOLPHINSCHEDULER_DIAGNOSIS_VERSIONS", "{}"))
    parsed = urlsplit(client.api_url)
    context["dolphinscheduler_version"] = versions.get(f"{parsed.scheme}://{parsed.netloc}")
    context["capabilities"] = CAPABILITIES.get(context["dolphinscheduler_version"])
    if not context["dolphinscheduler_version"]:
        missing.append("未配置当前海豚连接的服务版本。")

    state = task.get("state")
    context["task_execution"]["state"] = state
    if (log_attempt(task) != log_attempt(task_run.details)
            or (state != "FORCED_SUCCESS" and state != task_run.details.get("state"))):
        missing.append("海豚上的任务运行批次已变化，请先同步日志，再核对执行配置。")
        return context
    context["task_execution"]["verified"] = bool(state)
    runtime = as_object(task.get("taskParams"))
    engine = {"MYSQL": "mysql", "POSTGRESQL": "postgres"}.get(runtime.get("type"))
    if engine:
        context["database_reference"] = DATABASE_REFERENCE[engine]
    try:
        definition = task_definition(client, code, version) if version and code else {}
    except ValueError:
        definition = {}
    if not definition:
        missing.append("历史任务定义不可用，无法确认配置修改前值。")
    current = {}
    if code and version:
        try:
            current = as_object(client.get(f"projects/{client.project}/task-definition/{validate_code(code)}"))
            current_version = current.get("version")
            if (str(current.get("code")) == code and str(current.get("projectCode")) == client.project
                    and current.get("taskType") == task.get("taskType") and current_version is not None):
                context["current_task_version"] = str(current_version)
            else:
                current = {}
        except ValueError:
            pass
    if "current_task_version" not in context:
        missing.append("未确认海豚上的当前任务定义版本。")
    elif context["current_task_version"] != version:
        missing.append("海豚当前任务版本与失败时不同。修改前请对照当前定义。")
    definition_params = as_object(definition.get("taskParams"))
    raw_definition = {field: definition[field] for field in TASK_FIELDS if field in definition}
    context["task_definition"] = raw_definition
    context["localParams"] = definition_params.get("localParams", runtime.get("localParams"))
    runtime_parameters = {"execution": {key: runtime[key] for key in PARAM_FIELDS if key in runtime},
                          "variables": task.get("varPool"), "retry_times": task.get("retryTimes")}
    try:
        variables = client.variables(run_id)
    except ValueError:
        variables = {}
        missing.append("海豚未返回此运行的全局变量和实际任务变量。")
    local = variables.get("localParams")
    if isinstance(local, dict):
        runtime_parameters["resolved_local"] = local.get(task.get("name"), local.get(str(task_run.id)))
    context["workflow_global_params"] = variables.get("globalParams")
    context["task_runtime_params"] = runtime_parameters

    secrets = tuple(value for value in {client.token, provider_key, *secret_values(definition_params),
                                       *secret_values(runtime), *secret_values(variables),
                                       *secret_values(as_object(current.get("taskParams")))} if value)
    context["execution_code"] = {field: runtime[field] for field in CODE_FIELDS if isinstance(runtime.get(field), str)}
    if not context["execution_code"]:
        missing.append("执行代码未内嵌在任务实例中，外部资源需人工核验。")
    context["historical_definition"] = definition_values(definition)
    context["current_definition"] = definition_values(current) if current else None

    def scrub(value):
        if isinstance(value, dict):
            return {key: scrub(item) for key, item in value.items()}
        if isinstance(value, list):
            return [scrub(item) for item in value]
        if isinstance(value, str):
            if any(secret in value for secret in secrets):
                return "[已脱敏]"
            private = False
            lines = []
            for line in value.split("\n"):
                cleaned, private = redact_line(line, secrets, private)
                lines.append(cleaned)
            return "\n".join(lines)
        return value

    cleaned = scrub(redact_parameters(context, client.token))
    latest = cleaned["current_definition"]
    cleaned["definition_differences"] = definition_differences(cleaned["historical_definition"], latest) if latest else []
    return cleaned
