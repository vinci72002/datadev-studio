import hashlib
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.integrations.platforms.dolphinscheduler_runs import WorkflowRunClient
from app.modules.platform_connections.credentials import read_credentials
from app.modules.platform_connections.models import PlatformConnection
from app.modules.projects.models import Project
from app.modules.projects.router import Database, active_project

from .models import DeploymentPlan
from .run_models import TaskRun, TaskRunLog, WorkflowRun
from .run_redaction import redact_line, redact_parameters, secret_values

router = APIRouter(prefix="/projects/{project_id}/deployments/plans/{plan_id}/runs", tags=["运行日志"])

RUN_FIELDS = ("id", "name", "state", "startTime", "endTime", "duration", "workerGroup", "environmentCode",
              "tenantCode", "runTimes")
TASK_FIELDS = ("id", "name", "taskType", "state", "retryTimes", "maxRetryTimes", "startTime", "endTime",
               "workerGroup", "environmentCode", "host")
TERMINAL = {"SUCCESS", "FAILURE", "STOP", "KILL", "CANCEL", "FORCED_SUCCESS", "SKIPPED", "DISPATCH_FAILED"}


def load_plan(db: Database, project_id: UUID, plan_id: UUID, sync: bool) -> DeploymentPlan:
    query = select(DeploymentPlan).join(Project).where(
        active_project(project_id), DeploymentPlan.project_id == project_id, DeploymentPlan.id == plan_id,
    )
    plan = db.scalar(query.with_for_update(of=DeploymentPlan) if sync else query)
    if plan is None:
        raise HTTPException(404, "部署计划不存在。")
    if (plan.dolphinscheduler_submission or {}).get("status") != "submitted":
        raise HTTPException(409, "仅支持查看已提交到 DolphinScheduler 的工作流。")
    return plan


def client_for(db: Database, plan: DeploymentPlan) -> WorkflowRunClient:
    step = plan.plan["steps"][0]
    connection = db.get(PlatformConnection, UUID(step["connection_id"]))
    if connection is None or connection.platform != "dolphinscheduler":
        raise ValueError("DolphinScheduler 连接已不可用。")
    auth = read_credentials(connection.credential, platform="dolphinscheduler")
    return WorkflowRunClient(connection.api_url, auth["token"], step["parameters"]["project"],
                             plan.dolphinscheduler_submission["workflow_code"])


def record_run(db, plan_id, remote, client):
    run = db.get(WorkflowRun, (plan_id, remote["id"]))
    if run is None:
        run = WorkflowRun(plan_id=plan_id, id=remote["id"], details={})
        db.add(run)
    run.details = {**run.details, **redact_parameters({key: remote.get(key) for key in RUN_FIELDS}, client.token)}
    return run


def record_tasks(db, plan_id, run_id, rows, client):
    for row in rows:
        task = db.get(TaskRun, (plan_id, run_id, row["id"]))
        if task is None:
            task = TaskRun(plan_id=plan_id, run_id=run_id, id=row["id"], details={})
            db.add(task)
        task.details = redact_parameters({key: row.get(key) for key in TASK_FIELDS}, client.token)


@router.get("")
@router.post("")
def list_runs(project_id: UUID, plan_id: UUID, request: Request, db: Database) -> dict:
    sync = request.method == "POST"
    warning = None
    with db.begin():
        plan = load_plan(db, project_id, plan_id, sync)
        if sync:
            try:
                client = client_for(db, plan)
                for remote in client.runs():
                    record_run(db, plan_id, remote, client)
            except ValueError as error:
                warning = str(error)
        runs = db.scalars(select(WorkflowRun).where(WorkflowRun.plan_id == plan_id))
        return {"runs": sorted((run.details for run in runs),
                               key=lambda row: (row["startTime"] or "", row["id"]), reverse=True),
                "warning": warning}


@router.get("/{run_id}")
@router.post("/{run_id}")
def run_details(project_id: UUID, plan_id: UUID, run_id: int, request: Request, db: Database) -> dict:
    sync = request.method == "POST"
    warning = None
    with db.begin():
        plan = load_plan(db, project_id, plan_id, sync)
        run = db.get(WorkflowRun, (plan_id, run_id))
        if run is None:
            raise HTTPException(404, "运行实例不存在，请先同步实例列表。")
        if sync:
            try:
                client = client_for(db, plan)
                run = record_run(db, plan_id, client.run(run_id), client)
                record_tasks(db, plan_id, run_id, client.tasks(run_id), client)
                run.details = {**run.details, "parameters": redact_parameters(client.variables(run_id), client.token)}
            except ValueError as error:
                warning = str(error)
        tasks = db.scalars(select(TaskRun).where(TaskRun.plan_id == plan_id, TaskRun.run_id == run_id)
                           .order_by(TaskRun.id))
        return {"run": run.details, "tasks": [task.details for task in tasks], "warning": warning}


def log_attempt(details: dict) -> str:
    # Reread the final snapshot from the beginning after an incremental/live read.
    final = details["state"] in TERMINAL
    return f"{details['retryTimes']}:{details['startTime']}:{final}"


def collect_log(client, task, cached):
    details = task.details
    final = details["state"] in TERMINAL
    attempt = log_attempt(details)
    same_attempt = cached is not None and cached.attempt == attempt
    offset = cached.line_count if same_attempt and not cached.complete else 0
    private_block = cached.private_block if offset else False
    secrets = (client.token, *secret_values(client.variables(task.run_id)))
    lines = []
    limit = 500
    drained = False
    for _ in range(8):
        chunk = client.log(task.id, offset + len(lines), limit)
        for line in chunk:
            cleaned, private_block = redact_line(line, secrets, private_block)
            lines.append(cleaned)
        if len(chunk) < limit:
            drained = True
            break
    text = (cached.text if offset else "") + "".join(f"{line}\n" for line in lines)
    return {"text": text, "line_count": offset + len(lines), "attempt": attempt, "private_block": private_block,
            "complete": final and drained, "more": not drained}


@router.get("/{run_id}/tasks/{task_id}/log")
@router.post("/{run_id}/tasks/{task_id}/log")
def task_log(project_id: UUID, plan_id: UUID, run_id: int, task_id: int, request: Request, db: Database) -> dict:
    sync = request.method == "POST"
    warning = None
    more = False
    with db.begin():
        plan = load_plan(db, project_id, plan_id, sync)
        task = db.get(TaskRun, (plan_id, run_id, task_id))
        if task is None:
            raise HTTPException(404, "任务实例不存在，请先同步运行实例。")
        snapshot = db.get(TaskRunLog, (plan_id, run_id, task_id))
        if sync:
            try:
                client = client_for(db, plan)
                client.run(run_id)
                rows = [row for row in client.tasks(run_id) if row["id"] == task_id]
                if not rows:
                    raise ValueError("该任务实例在海豚中已不可用。")
                record_tasks(db, plan_id, run_id, rows, client)
                values = collect_log(client, task, snapshot)
                more = values.pop("more")
                if snapshot is None:
                    snapshot = TaskRunLog(plan_id=plan_id, run_id=run_id, task_id=task_id, **values)
                    db.add(snapshot)
                else:
                    for key, value in values.items():
                        setattr(snapshot, key, value)
            except ValueError as error:
                warning = str(error)
        return {"text": snapshot.text if snapshot else "",
                "log_hash": hashlib.sha256(snapshot.text.encode()).hexdigest() if snapshot else None,
                "complete": bool(snapshot and snapshot.complete and snapshot.attempt == log_attempt(task.details)),
                "cached": snapshot is not None, "more": more, "task": task.details, "warning": warning}
