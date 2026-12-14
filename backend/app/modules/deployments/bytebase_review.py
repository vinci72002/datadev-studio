import hashlib
import json
import re
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.integrations.platforms.bytebase import BytebaseError, api_request, bytebase_session, find_plan, upload_sheet
from app.modules.code_generation.artifacts import database_payload
from app.modules.platform_connections.credentials import read_credentials
from app.modules.platform_connections.models import PlatformConnection

PROJECT = re.compile(r"projects/[A-Za-z0-9_-]+")
DATABASE = re.compile(r"(?:(projects/[A-Za-z0-9_-]+)/)?(instances/[A-Za-z0-9_-]+/databases/[A-Za-z0-9_.-]+)")
ENVIRONMENT = re.compile(r"environments/[A-Za-z0-9_-]+")


def review_target(steps: list[dict]) -> tuple[str, str]:
    if not steps or any(
        step["platform"] != "bytebase" or step["capability"] != "database_change"
        or not step["path"].lower().endswith(".sql") for step in steps
    ):
        raise HTTPException(422, "Bytebase 审核计划仅接受数据库变更 SQL 文件。")
    first = steps[0]
    if any(step["parameters"] != first["parameters"] or step["connection_id"] != first["connection_id"] for step in steps):
        raise HTTPException(422, "一次提交只支持一个 Bytebase 连接、项目和数据库。")
    project = first["parameters"]["project"].removeprefix("projects/")
    project = f"projects/{project}"
    database = DATABASE.fullmatch(first["parameters"]["database"])
    if not PROJECT.fullmatch(project) or database is None or (database[1] and database[1] != project):
        raise HTTPException(422, "请填写有效的 Bytebase 项目 ID 和该项目下的数据库资源名。")
    return project, f"{project}/{database[2]}"


def target_sql(steps: list[dict], files: list[dict], *, dialect: str = "mysql", fixed: bool = False) -> str:
    contents = {file["path"]: file["content"] for file in files}
    statements = [database_payload(step["path"], contents[step["path"]], dialect, fixed=fixed) for step in steps]
    if any(not statement.rstrip().endswith(";") for statement in statements[:-1]):
        raise HTTPException(422, "合并多个 SQL 文件时，除最后一个文件外，每个文件须以分号结束。")
    return "\n\n".join(statements)


def resource(data: dict, prefix: str, identifier: str) -> str:
    name = data.get("name")
    if not isinstance(name, str) or not re.fullmatch(re.escape(prefix) + identifier, name):
        raise BytebaseError("Bytebase 未返回有效的资源 ID。", uncertain=True)
    return name


def update_issue(review: dict, issue: dict) -> None:
    status = "draft" if issue.get("draft") else "submitted"
    if issue.get("status") == "CANCELED":
        status = "canceled_draft" if issue.get("draft") else "canceled"
    review.update(
        status=status,
        issue_status=issue.get("status"), approval_status=issue.get("approvalStatus"),
        platform_title=issue.get("title") or review.get("platform_title"),
        rollout=issue.get("rollout"), error=None,
    )


def issue_url(base: str, issue: str) -> str:
    parts = urlsplit(base)
    if parts.hostname == "host.docker.internal":
        parts = parts._replace(netloc=f"127.0.0.1:{parts.port}" if parts.port else "127.0.0.1")
    return urlunsplit(parts).rstrip("/") + f"/{issue}"


def check_rollout_policy(client, target: dict, allow_automatic: bool) -> bool:
    environment = target.get("effectiveEnvironment")
    if not isinstance(environment, str) or not ENVIRONMENT.fullmatch(environment):
        raise BytebaseError("无法确认 Bytebase 目标环境，请在 Bytebase 检查工单草稿。")
    policy = api_request(client, "GET", f"{environment}/policies/ROLLOUT_POLICY", "读取发布策略")
    rollout = policy.get("rolloutPolicy")
    if policy.get("type") != "ROLLOUT_POLICY" or not isinstance(rollout, dict):
        raise BytebaseError("无法确认 Bytebase 发布策略，工单保持为草稿。")
    automatic = rollout.get("automatic", False)
    if automatic is not False and (automatic is not True or not allow_automatic):
        raise BytebaseError("Bytebase 目标环境已启用自动发布，请明确确认允许自动部署后再提交。")
    return automatic


def check_plan_readiness(client, plan: str, review: dict) -> None:
    try:
        result = api_request(client, "GET", f"{plan}/planCheckRun", "读取 SQL 检查状态")
    except BytebaseError as exc:
        if exc.status_code != 404:
            raise
        result = {}
    status = result.get("status")
    review["plan_check_status"] = status or "NOT_STARTED"
    if status in (None, "AVAILABLE", "PENDING", "RUNNING"):
        raise BytebaseError("Bytebase 的 SQL 检查尚未完成，当前工单已保存为草稿。检查结束后再次提交即可。")
    if status != "DONE":
        raise BytebaseError("Bytebase 的 SQL 检查未正常完成，请在工单中查看或重新运行检查。")
    if any(item.get("status") == "ERROR" for item in result.get("results", [])):
        raise BytebaseError("Bytebase 的 SQL 检查发现错误，请在工单中查看检查结果后再提交。")


def review_title(review: dict) -> str:
    if review.get("new_plan_title"):
        return review["new_plan_title"]
    # A request sent before the naming change may still need to recover its plan.
    title = f"DataDev Studio SQL 变更 {review.get('plan_scope') or review['identity'][:20]}"
    replaced = review.get("replaces_issue")
    return f"{title} 重提 #{replaced.rsplit('/', 1)[-1]}" if replaced else title


def name_new_plan(review: dict, local_plan_id: UUID, sql: str) -> None:
    statement = re.sub(r"\A(?:\s+|--[^\n]*(?:\n|$)|/\*.*?\*/)*", "", sql, flags=re.S)
    change = re.match(
        r"(CREATE|ALTER|DROP|TRUNCATE)\s+(?:OR\s+REPLACE\s+|UNIQUE\s+)?(TABLE|VIEW|INDEX)\b",
        statement, flags=re.I,
    )
    label = "数据库变更"
    if change:
        verb, object_type = (part.upper() for part in change.groups())
        action = {"CREATE": "创建", "ALTER": "修改", "DROP": "删除", "TRUNCATE": "清空"}
        objects = {"TABLE": "表", "VIEW": "视图", "INDEX": "索引"}
        label = action[verb] + objects[object_type]
    timestamp = datetime.now(ZoneInfo("America/Guatemala")).strftime("%Y-%m-%d %H:%M:%S")
    replaced = review.get("replaces_issue")
    attempt = replaced.rsplit("/", 1)[-1] if replaced else "initial"
    review.update(
        new_plan_title=f"{label} {timestamp}",
        plan_marker=f"DataDev deployment: {local_plan_id}/{attempt}",
    )


def resolve_draft(client, project: str, database: str, title: str, review: dict) -> None:
    config = {"targets": [database], "sheet": review["sheet"]}
    existing_plan = None
    if not review.get("plan"):
        marker = review.get("plan_marker")
        plan = find_plan(client, project, title, marker)
        if plan is None:
            if review.get("plan_uncertain"):
                raise BytebaseError("上次创建计划结果未确认，暂未重建。请刷新后重试查询，或在 Bytebase 核对。")
            try:
                plan = api_request(client, "POST", f"{project}/plans", "创建变更计划", json={
                    "title": title, "specs": [{"id": "datadev-sql", "changeDatabaseConfig": config}],
                    **({"description": marker} if marker else {}),
                })
                review["plan"] = resource(plan, f"{project}/plans/", r"[0-9]+")
            except BytebaseError as exc:
                review["plan_uncertain"] = exc.uncertain
                raise
        else:
            review["plan"] = resource(plan, f"{project}/plans/", r"[0-9]+")
            existing_plan = plan
        review.pop("plan_uncertain", None)
    else:
        existing_plan = api_request(client, "GET", review["plan"], "读取变更计划")
    if existing_plan is not None:
        specs = existing_plan.get("specs", [])
        if len(specs) != 1 or any(
            specs[0].get("changeDatabaseConfig", {}).get(key) != value for key, value in config.items()
        ):
            raise BytebaseError("Bytebase 已有计划的目标或 SQL 与预览不一致，请先在 Bytebase 核对。")
        if existing_plan.get("issue") and not review.get("issue"):
            review["issue"] = issue_from_plan(existing_plan, project)
    if review.get("issue"):
        issue = api_request(client, "GET", review["issue"], "读取工单")
    else:
        try:
            issue = api_request(client, "POST", f"{project}/issues", "创建工单草稿", json={
                "title": title, "type": "DATABASE_CHANGE", "plan": review["plan"], "draft": True,
            })
        except BytebaseError as exc:
            if exc.status_code != 409:
                raise
            plan = api_request(client, "GET", review["plan"], "查询已关联工单")
            if not plan.get("issue"):
                raise
            issue = api_request(client, "GET", issue_from_plan(plan, project), "读取已关联工单")
        review["issue"] = resource(issue, f"{project}/issues/", r"[0-9]+")
    if issue.get("plan", review["plan"]) != review["plan"]:
        raise BytebaseError("Bytebase 工单关联的计划与部署预览不一致。")
    review["issue_url"] = issue_url(review["api_url"], review["issue"])
    update_issue(review, issue)


def submit_review(
    connection: PlatformConnection, project: str, database: str, sql: str, previous: dict,
    *, local_plan_id: UUID, allow_automatic: bool = False, retry_canceled: bool = False,
) -> dict:
    identity = hashlib.sha256(json.dumps([connection.api_url.rstrip("/"), project, database, sql]).encode()).hexdigest()
    if previous and previous["identity"] != identity:
        raise HTTPException(409, "Bytebase 目标或 SQL 已变化，请重新保存部署预览。")
    review = {**previous, "identity": identity, "api_url": connection.api_url, "status": "failed", "error": None}
    # A legacy request may already have created an unscoped plan before timing out.
    if "plan_scope" not in review and not review.get("plan_uncertain"):
        review["plan_scope"] = str(local_plan_id)
    if not review.get("plan") and not review.get("plan_uncertain") and not review.get("new_plan_title"):
        name_new_plan(review, local_plan_id, sql)
    try:
        with bytebase_session(connection.api_url, **read_credentials(connection.credential)) as client:
            target = api_request(client, "GET", database, "校验目标数据库")
            if target.get("name") != database:
                raise BytebaseError("Bytebase 返回的数据库与计划目标不一致。")
            if not review.get("sheet"):
                sheet = upload_sheet(client, project, sql)
                review["sheet"] = resource(sheet, f"{project}/sheets/", r"[0-9a-f]{64}")
            title = review_title(review)
            resolve_draft(client, project, database, title, review)
            if review["status"] == "canceled_draft":
                if not retry_canceled:
                    raise BytebaseError("Bytebase 草稿已取消，请确认新建工单后再提交。")
                automatic = check_rollout_policy(client, target, allow_automatic)
                review["replaces_issue"] = review["issue"]
                review["plan_scope"] = str(local_plan_id)
                for field in ("plan", "issue", "issue_url", "issue_status", "approval_status", "platform_title", "rollout",
                              "rollout_status", "plan_uncertain"):
                    review.pop(field, None)
                review["status"] = "failed"
                name_new_plan(review, local_plan_id, sql)
                resolve_draft(client, project, database, review_title(review), review)
                if review["status"] == "submitted":
                    return review
                if review["status"] != "draft":
                    raise BytebaseError("未取得可提交的新草稿，请刷新工单状态。")
                review["automatic_rollout"] = automatic
            elif review["status"] == "draft":
                review["automatic_rollout"] = check_rollout_policy(client, target, allow_automatic)
            if review["status"] == "draft":
                check_plan_readiness(client, review["plan"], review)
                issue = api_request(client, "PATCH", review["issue"], "提交工单审核", params={"updateMask": "draft"},
                                    json={"name": review["issue"], "draft": False})
                if issue.get("name") != review["issue"]:
                    raise BytebaseError("无法确认提交结果，请刷新 Bytebase 工单状态。", uncertain=True)
                update_issue(review, issue)
    except (BytebaseError, ValueError) as exc:
        review["error"] = str(exc)
    return review


def issue_from_plan(plan: dict, project: str) -> str:
    return resource({"name": plan.get("issue")}, f"{project}/issues/", r"[0-9]+")


def refresh_review(api_url: str, credential: str | None, review: dict) -> dict:
    if review["api_url"] != api_url:
        return {**review, "error": "此连接地址已修改，请通过原 Bytebase 工单查看历史。"}
    try:
        with bytebase_session(api_url, **read_credentials(credential)) as client:
            if not review.get("issue"):
                plan = api_request(client, "GET", review["plan"], "查询已关联工单")
                if not plan.get("issue"):
                    return review
                review["issue"] = issue_from_plan(plan, review["plan"].split("/plans/", 1)[0])
            issue = api_request(client, "GET", review["issue"], "读取工单")
            if issue.get("plan", review["plan"]) != review["plan"]:
                raise BytebaseError("Bytebase 工单关联的计划与部署预览不一致。")
            review["issue_url"] = issue_url(api_url, review["issue"])
            update_issue(review, issue)
            if review["status"] == "submitted":
                try:
                    rollout = api_request(client, "GET", f"{review['plan']}/rollout", "读取发布状态")
                except BytebaseError as exc:
                    if exc.status_code != 404:
                        raise
                    review["rollout_status"] = "NOT_STARTED"
                    review["deployment_succeeded"] = False
                else:
                    statuses = [task.get("status") for stage in rollout.get("stages", [])
                                for task in stage.get("tasks", []) if task.get("status")]
                    review["rollout_status"] = rollout.get("status") or (", ".join(dict.fromkeys(statuses)) if statuses else "CREATED")
                    tasks = [task for stage in rollout.get("stages", []) for task in stage.get("tasks", [])]
                    review["deployment_succeeded"] = bool(tasks) and all(task.get("status") == "DONE" for task in tasks)
            else:
                review.pop("rollout_status", None)
                review.pop("deployment_succeeded", None)
    except (BytebaseError, ValueError) as exc:
        review["error"] = str(exc)
    return review
