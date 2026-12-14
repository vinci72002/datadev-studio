from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.integrations.platforms.dolphinscheduler import submit_sql_tasks, validate_code
from app.modules.platform_connections.credentials import read_credentials
from app.integrations.platforms.registry import PLATFORMS
from app.modules.code_generation.artifacts import check_deployment_sql, database_payload, runtime_type, sql_sections
from app.modules.code_generation.models import ProjectCode
from app.modules.code_generation.service import load_inputs
from app.modules.code_generation.review import review_delivery, sql_dialect
from app.modules.code_generation.schemas import CodeResult, DELIVERY_FILES
from app.modules.platform_connections.models import PlatformConnection
from app.modules.projects.router import Database, active_project
from app.modules.projects.models import Project
from app.modules.requirements.repository import ProjectNotFound

from .bytebase_review import refresh_review, review_target, submit_review, target_sql
from .models import DeploymentPlan

router = APIRouter(prefix="/projects/{project_id}/deployments", tags=["部署管理"])


class PlanFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=240)
    capability: str = Field(min_length=1, max_length=50)
    connection_id: UUID
    parameters: dict[str, str] = Field(default_factory=dict, max_length=10)
    depends_on: list[str] = Field(default_factory=list, max_length=60)


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: UUID
    environment: str = Field(min_length=1, max_length=80)
    files: list[PlanFile] = Field(min_length=1, max_length=60)


def project_code(db: Database, project_id: UUID) -> ProjectCode | None:
    if db.scalar(select(Project.id).where(active_project(project_id))) is None:
        raise HTTPException(404, "项目不存在。")
    return db.get(ProjectCode, project_id)


def build_plan(db: Database, project_id: UUID, body: PlanRequest, *, lock: bool = False) -> dict:
    try:
        state = load_inputs(db, project_id, lock=lock)
    except ProjectNotFound as exc:
        raise HTTPException(404, "项目不存在。") from exc
    code = db.get(ProjectCode, project_id)
    if not state.ready or code is None or not code.result or code.result_fingerprint != state.fingerprint:
        raise HTTPException(409, "请先准备与当前技术方案一致的项目代码。")
    if code.revision != body.revision:
        raise HTTPException(409, "代码文件已更新，请刷新后重新预览。")
    package = CodeResult.model_validate(code.result)
    findings = review_delivery(package, state.inputs) if state.inputs else []
    blocking = next((item for item in findings if item.blocking), None)
    if blocking:
        raise HTTPException(409, f"代码尚未通过自动审查。{blocking.path} · {blocking.rule} — {blocking.suggestion}")
    files = {file.path: file.content for file in package.files}
    dialect = sql_dialect(state.inputs)
    source_tables = {table["name"].lower() for table in state.inputs["database_metadata"]["tables"]}
    selected = {item.path: item for item in body.files}
    if len(selected) != len(body.files) or not selected.keys() <= files.keys():
        raise HTTPException(422, "待部署文件须来自当前交付物且仅能映射一次。")

    connections = {item.id: item for item in db.scalars(select(PlatformConnection).where(
        PlatformConnection.id.in_({file.connection_id for file in body.files}),
    ))}
    steps = {}
    for item in body.files:
        connection = connections.get(item.connection_id)
        if connection is None or connection.environment != body.environment:
            raise HTTPException(422, "请选择与目标环境一致的有效连接。")
        capability = PLATFORMS[connection.platform]["capabilities"].get(item.capability)
        if capability is None:
            raise HTTPException(422, "目标平台不支持所选交付物类型。")
        if item.capability == "workflow" and not item.path.lower().endswith((".json", ".yaml", ".yml")):
            raise HTTPException(422, "工作流需要 JSON 或 YAML 定义文件。SQL 内容请选择工作流 SQL 任务。")
        required = {field["key"] for field in capability["parameters"]}
        parameters = {key: value.strip() for key, value in item.parameters.items()}
        if item.capability == "workflow_sql":
            required = {"submit_mode", "project", "data_source", "task_name",
                        "workflow_code" if parameters.get("submit_mode") == "append" else "workflow_name"}
        if parameters.keys() != required or any(not value or len(value) > 500 for value in parameters.values()):
            raise HTTPException(422, "请完整填写平台目标参数。")
        dependencies = item.depends_on
        try:
            if item.capability == "database_change":
                database_payload(item.path, files[item.path], dialect, fixed=bool(package.workflow),
                                 source_tables=source_tables)
                if package.workflow:
                    dependencies = [path for path in DELIVERY_FILES[:DELIVERY_FILES.index(item.path)]
                                    if path in selected and selected[path].capability == "database_change"]
            elif item.capability == "workflow_sql":
                sql = sql_sections(files[item.path], dialect).run
                runtime_type(sql, dialect)
                check_deployment_sql(sql, dialect)
                if package.workflow:
                    task = next((task for task in package.workflow.tasks if task.path == item.path), None)
                    if task is None:
                        raise ValueError("此文件没有文档中声明的运行节点。")
                    parameters["task_name"] = task.name
                    if parameters["submit_mode"] == "create":
                        parameters["workflow_name"] = package.workflow.name
                    dependencies = task.depends_on
            elif package.workflow:
                raise ValueError("新版交付只包含数据库变更及 SQL 任务。")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        dependency_set = set(dependencies)
        if item.path in dependency_set or not dependency_set <= selected.keys() or len(dependency_set) != len(dependencies):
            raise HTTPException(422, "依赖须引用其他已选文件，且不能重复。")
        for path in dependencies:
            dependency = selected[path]
            if dependency.capability == "workflow":
                raise HTTPException(422, "部署文件不能依赖工作流运行。")
            if dependency.capability == "compute" and (
                item.capability == "database_change" or dependency.connection_id != item.connection_id
            ):
                raise HTTPException(422, "计算脚本须供同一目标连接中的任务引用。")
        steps[item.path] = {
            **item.model_dump(mode="json"), "parameters": parameters, "depends_on": dependencies, "platform": connection.platform,
            "connection_name": connection.name, "label": capability["label"],
        }

    if any(step["capability"] == "workflow_sql" for step in steps.values()):
        if package.workflow and set(steps) != {task.path for task in package.workflow.tasks}:
            raise HTTPException(422, "请选择 README 中的全部工作流节点。")
        validate_workflow_plan(list(steps.values()))

    ordered = []
    done = set()
    while steps:
        current = [path for path, step in steps.items() if set(step["depends_on"]) <= done]
        if not current:
            raise HTTPException(422, "待部署文件存在循环依赖。")
        for path in current:
            ordered.append({"order": len(ordered) + 1, **steps.pop(path)})
            done.add(path)
    return {"environment": body.environment, "revision": str(body.revision), "steps": ordered, "status": "preview_only",
            "dialect": dialect, "workflow": package.workflow.model_dump() if package.workflow else None}


def validate_workflow_plan(steps: list[dict]) -> None:
    if any(step["capability"] != "workflow_sql" for step in steps):
        raise HTTPException(422, "海豚工作流计划只能包含同一工作流的 SQL 任务。")
    target_keys = ("submit_mode", "project", "workflow_code", "workflow_name")
    first = steps[0]
    names = set()
    for step in steps:
        params = step["parameters"]
        if step["connection_id"] != first["connection_id"] or any(
            params.get(key) != first["parameters"].get(key) for key in target_keys
        ):
            raise HTTPException(422, "同一计划请选择同一连接、项目、提交方式及工作流。")
        if params["submit_mode"] not in {"create", "append"}:
            raise HTTPException(422, "请选择有效的工作流提交方式。")
        try:
            for key in ("project", "data_source", "workflow_code"):
                if key in params:
                    validate_code(params[key])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        for key in ("task_name", "workflow_name"):
            if key in params and (len(params[key]) > 100 or not params[key].isprintable()):
                raise HTTPException(422, "任务和工作流名称最多 100 个字符，且不能包含控制字符。")
        name = params["task_name"].casefold()
        if name in names:
            raise HTTPException(422, "同一工作流中的任务名称不能重复。")
        names.add(name)


@router.get("")
def overview(project_id: UUID, db: Database) -> dict:
    code = project_code(db, project_id)
    state = load_inputs(db, project_id)
    ready = bool(state.ready and state.inputs and code and code.result and code.result_fingerprint == state.fingerprint
                 and not any(item.blocking for item in review_delivery(CodeResult.model_validate(code.result), state.inputs)))
    plan_records = db.scalars(select(DeploymentPlan).where(
        DeploymentPlan.project_id == project_id,
    ).order_by(DeploymentPlan.created_at.desc()).limit(30))
    package = CodeResult.model_validate(code.result) if code and code.result else None
    available = []
    if package:
        for file in package.files:
            info = file.model_dump(exclude={"content"})
            if package.workflow and state.inputs:
                capabilities = []
                try:
                    database_payload(file.path, file.content, sql_dialect(state.inputs), fixed=True)
                    capabilities.append("database_change")
                except ValueError:
                    pass
                if file.path in {task.path for task in package.workflow.tasks}:
                    capabilities.append("workflow_sql")
                if not capabilities:
                    continue
                info["capabilities"] = capabilities
            available.append(info)
    return {
        "ready": ready,
        "revision": code.revision if code else None,
        "files": available,
        "workflow": package.workflow.model_dump() if package and package.workflow else None,
        "plans": [{"id": item.id, "created_at": item.created_at, "bytebase_review": item.bytebase_review,
                   "dolphinscheduler_submission": item.dolphinscheduler_submission, **item.plan} for item in plan_records],
        "deployments": [],
    }


@router.post("/preview")
def preview(project_id: UUID, body: PlanRequest, db: Database) -> dict:
    return build_plan(db, project_id, body)


@router.post("/plans", status_code=201)
def save_plan(project_id: UUID, body: PlanRequest, db: Database) -> dict:
    with db.begin():
        plan = build_plan(db, project_id, body, lock=True)
        record = DeploymentPlan(id=uuid4(), project_id=project_id, plan=plan)
        db.add(record)
        db.flush()
        return {"id": record.id, "created_at": record.created_at, **plan}

def saved_plan(db: Database, project_id: UUID, plan_id: UUID) -> DeploymentPlan:
    plan = db.scalar(select(DeploymentPlan).where(
        DeploymentPlan.project_id == project_id, DeploymentPlan.id == plan_id,
    ).with_for_update())
    if plan is None:
        raise HTTPException(404, "部署预览不存在。")
    return plan


@router.delete("/plans/{plan_id}", status_code=204)
def delete_plan(project_id: UUID, plan_id: UUID, db: Database) -> Response:
    with db.begin():
        project_code(db, project_id)
        db.delete(saved_plan(db, project_id, plan_id))
    return Response(status_code=204)


@router.post("/plans/{plan_id}/dolphinscheduler-submission")
def submit_dolphinscheduler(project_id: UUID, plan_id: UUID, db: Database) -> dict:
    with db.begin():
        record = saved_plan(db, project_id, plan_id)
        previous = record.dolphinscheduler_submission or {}
        if previous.get("status") == "submitted":
            return previous
        saved = record.plan
        request = PlanRequest(
            environment=saved["environment"], revision=saved["revision"],
            files=[{key: step[key] for key in PlanFile.model_fields} for step in saved["steps"]],
        )
        plan = build_plan(db, project_id, request, lock=True)
        steps = plan["steps"]
        validate_workflow_plan(steps)
        connection = db.get(PlatformConnection, request.files[0].connection_id, with_for_update=True)
        code = db.get(ProjectCode, project_id)
        source = {file["path"]: file["content"] for file in code.result["files"]}
        files = {step["path"]: sql_sections(source[step["path"]], plan["dialect"]).run for step in steps}
        if any(not files[step["path"]].strip() for step in steps):
            raise HTTPException(422, "SQL 任务文件不能为空。")
        try:
            auth = read_credentials(connection.credential, platform="dolphinscheduler")
            result = submit_sql_tasks(connection.api_url, auth["token"], steps, files, record.id,
                                      dialect=plan["dialect"], workflow=plan["workflow"])
        except ValueError as exc:
            result = {"status": "failed", "error": str(exc)}
        except (KeyError, TypeError, AttributeError):
            result = {"status": "failed", "error": "DolphinScheduler 返回的工作流定义不完整，请核对平台状态。"}
        record.dolphinscheduler_submission = result
        return result


class ReviewConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allow_automatic_rollout: bool = False
    retry_canceled_draft: bool = False


@router.post("/plans/{plan_id}/bytebase-review")
def create_bytebase_review(
    project_id: UUID, plan_id: UUID, db: Database, body: ReviewConfirmation | None = None,
) -> dict:
    with db.begin():
        record = saved_plan(db, project_id, plan_id)
        previous = record.bytebase_review or {}
        if previous.get("status") == "submitted":
            return previous
        saved = record.plan
        steps = saved["steps"]
        request = PlanRequest(
            environment=saved["environment"], revision=saved["revision"],
            files=[{key: step[key] for key in PlanFile.model_fields} for step in steps],
        )
        plan = build_plan(db, project_id, request, lock=True)
        project, database = review_target(plan["steps"])
        code = db.get(ProjectCode, project_id)
        connection = db.get(PlatformConnection, request.files[0].connection_id)
        try:
            sql = target_sql(plan["steps"], code.result["files"], dialect=plan["dialect"], fixed=bool(plan["workflow"]))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        confirmation = body or ReviewConfirmation()
        record.bytebase_review = submit_review(
            connection, project, database, sql, previous,
            local_plan_id=record.id,
            allow_automatic=confirmation.allow_automatic_rollout, retry_canceled=confirmation.retry_canceled_draft,
        )
        return record.bytebase_review


@router.post("/plans/{plan_id}/bytebase-review/refresh")
def sync_bytebase_review(project_id: UUID, plan_id: UUID, db: Database) -> dict:
    with db.begin():
        project_code(db, project_id)
        record = saved_plan(db, project_id, plan_id)
        review = dict(record.bytebase_review or {})
        if not (review.get("issue") or review.get("plan")):
            raise HTTPException(409, "尚未获得 Bytebase 计划。")
        connection = db.get(PlatformConnection, UUID(record.plan["steps"][0]["connection_id"]))
        if connection is None or connection.platform != "bytebase":
            raise HTTPException(409, "原 Bytebase 连接已不可用。")
        record.bytebase_review = refresh_review(connection.api_url, connection.credential, review)
        return record.bytebase_review


@router.post("/history/refresh")
def refresh_deployment_history(project_id: UUID, db: Database, active_only: bool = False) -> dict:
    project_code(db, project_id)
    plans = db.scalars(select(DeploymentPlan).where(
        DeploymentPlan.project_id == project_id,
    ).order_by(DeploymentPlan.created_at.desc()).limit(30))
    snapshots = {}
    requests = {}
    results = {}
    for plan in plans:
        review = plan.bytebase_review or {}
        reference = review.get("issue") or review.get("plan")
        if not reference or (
            active_only and review.get("platform_title") and not review.get("error") and (
                review.get("deployment_succeeded") or review.get("issue_status") == "CANCELED"
            )
        ):
            continue
        connection_id = UUID(plan.plan["steps"][0]["connection_id"])
        key = (connection_id, review["api_url"], reference)
        snapshots[plan.id] = (key, review)
        connection = db.get(PlatformConnection, connection_id)
        if connection is None or connection.platform != "bytebase":
            results[key] = {**review, "error": "原 Bytebase 连接已不可用。"}
        else:
            requests.setdefault(key, (connection.api_url, connection.credential, dict(review)))
    db.rollback()
    if requests:
        with ThreadPoolExecutor(max_workers=4) as pool:
            calls = {key: pool.submit(refresh_review, *args) for key, args in requests.items()}
            results.update({key: future.result() for key, future in calls.items()})
    updated = {}
    with db.begin():
        for plan_id in sorted(snapshots):
            key, original = snapshots[plan_id]
            current = db.get(DeploymentPlan, plan_id, with_for_update=True)
            if current and current.bytebase_review == original:
                synced = results[key]
                # Shared Bytebase issues can be referenced by more than one local plan.
                fields = ("status", "issue", "issue_status", "approval_status", "platform_title", "issue_url",
                          "rollout_status", "deployment_succeeded", "error")
                current.bytebase_review = {**original, **{field: synced.get(field) for field in fields}}
            if current:
                updated[str(plan_id)] = current.bytebase_review
    return updated
