import re
import unicodedata
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.modules.requirements.schemas import AnalysisRead, StrictModel, Text
from app.modules.solutions.schemas import DesignRisk

FilePath = Annotated[str, StringConstraints(min_length=1, max_length=240)]
FileContent = Annotated[str, StringConstraints(min_length=1, max_length=200_000)]
ProjectSlug = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")]
Revision = Annotated[UUID, Field(strict=False)]
INVALID_PATH_CHAR = re.compile(r'[\\<>:"|?*\x00-\x1f\x7f\ud800-\udfff]')
RESERVED_PATH_SEGMENT = re.compile(r"^(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?:\.|$)", re.I)
DELIVERY_FILES = ("README.md", "01_ddl.sql", "02_job.sql", "03_dq.sql")
TaskPath = Literal["02_job.sql", "03_dq.sql"]


class WorkflowParameter(StrictModel):
    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z_]\w{0,63}$")]
    type: Literal["VARCHAR", "DATE", "INTEGER", "LONG", "DOUBLE", "BOOLEAN", "TIMESTAMP"]
    default: Text | None

    def dolphin_parameter(self) -> dict:
        return {"prop": self.name, "type": self.type, "value": self.default or "", "direct": "IN"}


class WorkflowTask(StrictModel):
    path: TaskPath
    name: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    depends_on: list[TaskPath] = Field(max_length=1)
    parameters: list[WorkflowParameter] = Field(max_length=30)


class WorkflowDefinition(StrictModel):
    name: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    tasks: list[WorkflowTask] = Field(min_length=2, max_length=2)
    global_parameters: list[WorkflowParameter] = Field(max_length=30)
    cron: Text | None
    timezone: Text | None

    @model_validator(mode="after")
    def check_workflow(self):
        if {task.path for task in self.tasks} != set(DELIVERY_FILES[2:]):
            raise ValueError("工作流须为计算与质量检查分别定义一个 SQL 节点。")
        if len({task.name.casefold() for task in self.tasks}) != 2:
            raise ValueError("工作流任务名称须唯一。")
        if any(not name.isprintable() or name != name.strip() for name in [self.name, *(t.name for t in self.tasks)]):
            raise ValueError("工作流及任务名称须为可打印文本且无首尾空白。")
        nodes = {task.path: task for task in self.tasks}
        if any(task.path in task.depends_on or any(nodes[path].depends_on for path in task.depends_on)
               for task in self.tasks):
            raise ValueError("工作流依赖不能成环。")
        for parameters in [self.global_parameters, *(task.parameters for task in self.tasks)]:
            if len({item.name for item in parameters}) != len(parameters):
                raise ValueError("同一参数作用域内的名称须唯一。")
        return self


def validate_path(path: str) -> str:
    if INVALID_PATH_CHAR.search(path):
        raise ValueError("文件路径须使用可移植的相对路径。")
    for part in path.split("/"):
        if not part or part != part.strip() or part.endswith(".") or part.casefold() == ".git" or RESERVED_PATH_SEGMENT.match(part):
            raise ValueError("文件路径包含无效目录或保留名称。")
    return path


def validate_content(content: str) -> str:
    if not content.strip() or "\x00" in content:
        raise ValueError("文件内容不能为空或包含空字符。")
    try:
        content.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("文件内容必须为有效 UTF-8 文本。") from exc
    return content


class GeneratedFile(StrictModel):
    path: FilePath
    language: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    description: Text
    content: FileContent

    _path = field_validator("path")(validate_path)
    _content = field_validator("content")(validate_content)


class CodeResult(StrictModel):
    project_name: ProjectSlug
    files: list[GeneratedFile] = Field(max_length=60)
    implementation_notes: list[Text] = Field(max_length=30)
    unresolved_issues: list[Text] = Field(max_length=30)
    workflow: WorkflowDefinition | None = None

    @model_validator(mode="after")
    def unique_paths(self):
        files = set()
        directories = set()
        for file in self.files:
            key = unicodedata.normalize("NFC", file.path).casefold()
            if key in files or key in directories:
                raise ValueError("存在重复文件路径或文件与目录同名。")
            parts = key.split("/")
            for index in range(1, len(parts)):
                parent = "/".join(parts[:index])
                if parent in files:
                    raise ValueError("存在文件与目录同名的路径。")
                directories.add(parent)
            files.add(key)
        return self


class GeneratedCodeResult(CodeResult):
    files: list[GeneratedFile] = Field(min_length=4, max_length=4)
    workflow: WorkflowDefinition

    @model_validator(mode="after")
    def fixed_delivery(self):
        if {file.path for file in self.files} != set(DELIVERY_FILES):
            raise ValueError("必须且只能交付 README.md、01_ddl.sql、02_job.sql、03_dq.sql 四个根目录文件。")
        self.files.sort(key=lambda file: DELIVERY_FILES.index(file.path))
        return self


class ModelFileContent(StrictModel):
    description: Text
    content: FileContent


class ModelDeliveryFiles(StrictModel):
    readme: ModelFileContent = Field(alias="README.md")
    ddl: ModelFileContent = Field(alias="01_ddl.sql")
    job: ModelFileContent = Field(alias="02_job.sql")
    dq: ModelFileContent = Field(alias="03_dq.sql")


class ModelCodeResponse(StrictModel):
    project_name: ProjectSlug
    files: ModelDeliveryFiles
    implementation_notes: list[Text] = Field(max_length=30)
    unresolved_issues: list[Text] = Field(max_length=30)
    workflow: WorkflowDefinition


class ReviewFinding(StrictModel):
    path: str
    rule: str
    suggestion: str
    blocking: bool
    severity: Literal["error", "risk", "environment"] = "error"
    line: int | None = None


class CodeCandidate(StrictModel):
    result: CodeResult
    revision: Revision
    fingerprint: str
    model: str | None = None
    edited: bool = False


class CodeRead(AnalysisRead):
    solution_ready: bool
    candidate: CodeCandidate | None = None
    candidate_stale: bool = False
    candidate_findings: list[ReviewFinding] = Field(default_factory=list)
    review_status: Literal["none", "blocked", "passed", "stale"] = "none"
    delivery_status: Literal["none", "ready", "stale", "blocked"] = "none"
    validation_status: Literal["not_verified"] = "not_verified"
    generation_metadata: dict | None = None
    confirmed_decisions: list[Text] = Field(default_factory=list)
    result: CodeResult | None = None
    revision: UUID | None = None
    edited: bool = False
    file_count: int = 0
    review_findings: list[ReviewFinding] = Field(default_factory=list)
    design_assumptions: list[DesignRisk] = Field(default_factory=list)


class GenerateRequest(StrictModel):
    overwrite_edits: bool = False
    expected_revision: Revision | None = None
    confirmed_decisions: list[Text] | None = Field(default=None, max_length=30)


class FileUpdate(StrictModel):
    path: FilePath
    content: FileContent
    expected_revision: Revision

    _path = field_validator("path")(validate_path)
    _content = field_validator("content")(validate_content)
