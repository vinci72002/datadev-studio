import json
import os
import re
from urllib.parse import urlsplit

import httpx

from app.modules.code_generation.artifacts import runtime_type
from app.modules.code_generation.schemas import WorkflowDefinition

def request(api_url: str, token: str, resource: str, *, method="GET", params=None, data=None):
    parsed = urlsplit(api_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    allowed = {entry.strip().rstrip("/") for entry in os.getenv(
        "DOLPHINSCHEDULER_TEST_ORIGINS", "http://host.docker.internal:12345",
    ).split(",")}
    if origin not in allowed:
        return "not_executed", "此地址未列入后端 DOLPHINSCHEDULER_TEST_ORIGINS，未发送 Token。", {}
    if not token.isascii() or any(ord(char) < 33 or ord(char) > 126 for char in token):
        return "failed", "访问 Token 格式不正确，请重新复制 Token 原文。", {}
    try:
        with httpx.Client(timeout=6, follow_redirects=False, trust_env=False) as client:
            response = client.request(method, f"{api_url.rstrip('/')}/{resource}", headers={"token": token},
                                      params=params, data=data)
        if response.status_code in (401, 403):
            return "failed", f"DolphinScheduler 拒绝请求（HTTP {response.status_code}），请检查 Token 有效期和用户权限。", {}
        if not response.is_success:
            return "failed", f"DolphinScheduler 接口返回 HTTP {response.status_code}，请核对 API 地址。", {}
        payload = response.json()
    except httpx.HTTPError:
        return "failed", "无法访问 DolphinScheduler 接口，请检查容器网络和 API 端口。", {}
    except ValueError:
        return "failed", "DolphinScheduler 接口没有返回 JSON，请检查 API 地址。", {}
    if not isinstance(payload, dict) or "code" not in payload:
        return "failed", "DolphinScheduler 接口响应格式不符合预期。", {}
    if payload["code"] != 0:
        code = payload["code"]
        suffix = f"（业务代码 {code}）" if type(code) is int else ""
        return "failed", f"DolphinScheduler 拒绝请求{suffix}，请检查 Token 有效期和用户权限。", {}
    return "connected", "DolphinScheduler 连接成功，已验证 Token 和项目列表读取。", payload


def request_page(api_url: str, token: str, resource: str, page: int, size: int) -> tuple[str, str, dict]:
    return request(api_url, token, resource, params={"pageNo": page, "pageSize": size})


def test_dolphinscheduler(api_url: str, token: str) -> tuple[str, str]:
    status, message, _ = request_page(api_url, token, "projects", 1, 1)
    return status, message


def list_dolphinscheduler_targets(api_url: str, token: str, resource: str) -> list[dict[str, str]]:
    key = "id" if resource == "datasources" else "code"
    return [{"value": str(item[key]), "label": item["name"]}
            for item in paged_items(api_url, token, resource)
            if item.get(key) is not None and item.get("name")]


def paged_items(api_url, token, resource):
    page, size = 1, 50
    while True:
        status, message, payload = request_page(api_url, token, resource, page, size)
        if status != "connected":
            raise ValueError(message)
        data = payload.get("data")
        items = data.get("totalList") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ValueError("DolphinScheduler 未返回有效的分页列表。")
        yield from items
        total = data.get("total")
        if len(items) < size or (isinstance(total, int) and page * size >= total):
            return
        page += 1


def validate_code(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{0,18}", value) or int(value) > 2**63 - 1:
        raise ValueError("DolphinScheduler 目标编码无效。")
    return value


def workflow_resource(project: str) -> str:
    return f"projects/{validate_code(project)}/workflow-definition"


def submit_sql_tasks(api_url, token, steps, files, plan_id, *, dialect="mysql", workflow=None):
    target = steps[0]["parameters"]
    manifest = WorkflowDefinition.model_validate(workflow) if workflow else None
    task_specs = {task.path: task for task in manifest.tasks} if manifest else {}
    global_params = [item.dolphin_parameter() for item in manifest.global_parameters] if manifest else []
    project = target["project"]
    resource = workflow_resource(project)
    names = [step["parameters"]["task_name"] for step in steps]
    marker = f"DataDev Studio plan {plan_id}"

    def call(path, **kwargs):
        status, message, payload = request(api_url, token, path, **kwargs)
        if status != "connected":
            raise ValueError(message)
        return payload.get("data")

    projects = {str(item["code"]): item["name"] for item in paged_items(api_url, token, "projects")}
    if project not in projects:
        raise ValueError("目标项目已不可用，请重新选择。")

    append = target["submit_mode"] == "append"
    workflow_code = target.get("workflow_code")
    if not append:
        matches = [item for item in paged_items(api_url, token, resource)
                   if item.get("name") == target["workflow_name"]]
        if matches:
            workflow_code = str(matches[0]["code"])

    detail = call(f"{resource}/{workflow_code}") if workflow_code else None
    existing = detail["workflowDefinition"] if detail else {}
    tasks = list(detail["taskDefinitionList"]) if detail else []
    relations = list(detail["workflowTaskRelationList"]) if detail else []
    if manifest and append and detail:
        existing_params = existing.get("globalParams") or []
        if isinstance(existing_params, str):
            existing_params = json.loads(existing_params)
        indexed = {param["prop"]: param for param in existing_params}
        if existing.get("name") != manifest.name or any(
            any(indexed.get(param["prop"], {}).get(key) != value for key, value in param.items())
            for param in global_params
        ):
            raise ValueError("已有工作流名称或全局参数与 README 的部署定义不一致。")
    normalized_names = {name.casefold() for name in names}
    matching = [task for task in tasks if task["name"].casefold() in normalized_names]
    if detail and not append and existing.get("description") != marker:
        raise ValueError("工作流名称已存在，请更换名称或选择添加任务节点。")
    recovered = len(matching) == len(names) and all(task.get("description") == marker for task in matching)
    if not recovered and matching:
        raise ValueError("目标工作流已有同名任务，请更换任务名称。")
    if not recovered and detail and existing.get("releaseState") != "OFFLINE":
        raise ValueError("工作流已上线或状态未知，请在 DolphinScheduler 中确认下线后重试。")
    if detail and not append and not recovered:
        raise ValueError("检测到同一计划的工作流，但任务不完整，请在 DolphinScheduler 核对。")

    if not recovered:
        sources = {str(item["id"]): item for item in paged_items(api_url, token, "datasources")}
        if any(step["parameters"]["data_source"] not in sources for step in steps):
            raise ValueError("数据源已不可用，请重新选择。")
        codes = call(f"projects/{project}/task-definition/gen-task-codes", params={"genNum": len(steps)})
        if not isinstance(codes, list) or len(codes) != len(steps) or len(set(codes)) != len(steps):
            raise ValueError("DolphinScheduler 未返回完整任务编码。")
        codes = {step["path"]: int(code) for step, code in zip(steps, codes)}
        locations = existing.get("locations") or []
        if isinstance(locations, str):
            locations = json.loads(locations)
        locations = list(locations)
        y = max((point["y"] for point in locations), default=0) + 160
        for index, step in enumerate(steps):
            path, params = step["path"], step["parameters"]
            code = codes[path]
            source = sources[params["data_source"]]
            if not source.get("type"):
                raise ValueError("DolphinScheduler 未返回数据源类型。")
            sql = files[path]
            task = task_specs.get(path)
            tasks.append({
                "code": code, "name": params["task_name"], "description": marker,
                "taskType": "SQL", "flag": "YES", "taskPriority": "MEDIUM",
                "workerGroup": "default", "environmentCode": -1, "failRetryTimes": 0,
                "failRetryInterval": 1, "timeoutFlag": "CLOSE", "timeout": 0, "delayTime": 0,
                "taskParams": {
                    "type": source["type"], "datasource": int(params["data_source"]),
                    "sql": sql, "sqlType": runtime_type(sql, dialect),
                    "localParams": [param.dolphin_parameter() for param in task.parameters] if task else [],
                    "preStatements": [], "postStatements": [],
                },
            })
            for upstream in step["depends_on"] or [None]:
                relations.append({"preTaskCode": codes[upstream] if upstream else 0,
                                  "preTaskVersion": 1 if upstream else 0, "postTaskCode": code,
                                  "postTaskVersion": 1, "conditionType": "NONE", "conditionParams": {}})
            locations.append({"taskCode": code, "x": 150 + index * 170, "y": y})
        fields = {
            "name": existing.get("name") if append else target["workflow_name"],
            "description": (existing.get("description") or "") if append else marker,
            "globalParams": (existing.get("globalParams") or "[]") if append else json.dumps(global_params),
            "locations": json.dumps(locations),
            "timeout": existing.get("timeout", 0), "executionType": existing.get("executionType") or "PARALLEL",
            "taskRelationJson": json.dumps(relations), "taskDefinitionJson": json.dumps(tasks),
        }
        if not isinstance(fields["globalParams"], str):
            fields["globalParams"] = json.dumps(fields["globalParams"])
        if append:
            latest = call(f"{resource}/{workflow_code}")
            if latest != detail or latest["workflowDefinition"].get("releaseState") != "OFFLINE":
                raise ValueError("工作流版本或上线状态已变化，请刷新后重试。")
            call(f"{resource}/{workflow_code}", method="PUT", data=fields)
        else:
            created = call(resource, method="POST", data=fields)
            if not isinstance(created, dict) or not created.get("code"):
                raise ValueError("DolphinScheduler 未返回工作流编码，请重试核对提交结果。")
            workflow_code = str(created["code"])
        persisted = call(f"{resource}/{workflow_code}")
        existing = persisted["workflowDefinition"]
        confirmed = {task["name"] for task in persisted["taskDefinitionList"] if task.get("description") == marker}
        if confirmed != set(names):
            raise ValueError("DolphinScheduler 未确认全部任务已保存，请在平台核对后重试。")

    parsed = urlsplit(api_url)
    public_origin = (parsed.netloc.replace("host.docker.internal", "localhost", 1)
                     if parsed.hostname == "host.docker.internal" else parsed.netloc)
    return {
        "status": "submitted", "project": projects[project], "workflow_name": existing["name"],
        "workflow_code": workflow_code, "tasks": names, "release_state": existing.get("releaseState"),
        "workflow_url": f"{parsed.scheme}://{public_origin}{parsed.path.rstrip('/')}/ui/projects/{project}/workflow/definitions/{workflow_code}",
    }
