from .dolphinscheduler import request, validate_code


class WorkflowRunClient:
    def __init__(self, api_url: str, token: str, project: str, workflow: str):
        self.api_url = api_url
        self.token = token
        self.project = validate_code(project)
        self.workflow = validate_code(workflow)
        self.resource = f"projects/{self.project}/workflow-instances"

    def get(self, path: str, **params):
        status, message, payload = request(self.api_url, self.token, path, params=params)
        if status != "connected":
            raise ValueError(message)
        return payload.get("data")

    def runs(self):
        size = 50
        page = 1
        while True:
            data = self.get(self.resource, workflowDefinitionCode=self.workflow, pageNo=page, pageSize=size)
            rows = data.get("totalList") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise ValueError("海豚返回的运行实例列表格式无效。")
            for row in rows:
                if str(row.get("workflowDefinitionCode")) == self.workflow and str(row.get("projectCode", self.project)) == self.project:
                    yield row
            total = data.get("total")
            if len(rows) < size or (isinstance(total, int) and page * size >= total):
                break
            page += 1

    def run(self, run_id: int) -> dict:
        data = self.get(f"{self.resource}/{run_id}")
        if (not isinstance(data, dict) or str(data.get("workflowDefinitionCode")) != self.workflow
                or str(data.get("projectCode", self.project)) != self.project):
            raise ValueError("该运行实例已不可用或不属于此工作流。")
        return data

    def tasks(self, run_id: int) -> list[dict]:
        data = self.get(f"{self.resource}/{run_id}/tasks")
        rows = data.get("taskList") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValueError("海豚返回的任务实例列表格式无效。")
        return [row for row in rows if str(row.get("workflowInstanceId")) == str(run_id)
                and str(row.get("projectCode", self.project)) == self.project]

    def variables(self, run_id: int) -> dict:
        data = self.get(f"{self.resource}/{run_id}/view-variables")
        if not isinstance(data, dict):
            raise ValueError("海豚返回的运行参数格式无效。")
        return {key: data.get(key) for key in ("globalParams", "localParams")}

    def log(self, task_id: int, offset: int, limit: int) -> list[str]:
        data = self.get(f"log/{self.project}/detail", taskInstanceId=task_id, skipLineNum=offset, limit=limit)
        if not isinstance(data, str):
            raise ValueError("海豚返回的任务日志格式无效。")
        # The first response includes a synthetic path/host header outside the paged log.
        lines = data.removesuffix("\n").split("\n") if data else []
        return [line.removesuffix("\r") for line in (lines if offset else lines[1:])]
