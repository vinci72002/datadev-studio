import re
from dataclasses import dataclass

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError

from .schemas import CodeResult, WorkflowParameter

SECTION = re.compile(r"(?im)^[ \t]*--[ \t]+datadev:[ \t]*(deploy|run)[ \t]*\r?$")
README_BLOCK = re.compile(r"(?s)\n?<!-- datadev:workflow -->.*?<!-- /datadev:workflow -->\n?")
BIND = re.compile(r"\$\{([A-Za-z_]\w*)\}")
JOB_FILES = ("02_job.sql", "03_dq.sql")
SQL_TOKEN = re.compile(r"""'(?:''|\\.|[^'\\])*'|"(?:""|\\.|[^"\\])*"|`(?:``|[^`])*`|--[^\n]*|#[^\n]*|/\*[\s\S]*?\*/""")
EXECUTABLE_COMMENT = re.compile(r"/\*(?:!|M!)", re.I)
MYSQL_DEFINITION = re.compile(
    r"DELIMITER[ \t]+(\$\$|//)[ \t]*\r?\n"
    r"(CREATE\s+PROCEDURE\b(?:(?!\1)[\s\S])+?\bEND)[ \t]*\1[ \t]*\r?\n"
    r"DELIMITER[ \t]+;[ \t]*", re.I,
)


@dataclass(frozen=True)
class SqlSections:
    deploy: str | None
    run: str


def sql_sections(content: str, dialect: str) -> SqlSections:
    if EXECUTABLE_COMMENT.search(content):
        raise ValueError("SQL 不得包含可执行版本注释。")
    markers = list(SECTION.finditer(content))
    if not markers:
        return SqlSections(None, content.strip())
    if [match[1].lower() for match in markers] != ["deploy", "run"] or content[:markers[0].start()].strip():
        raise ValueError("例程文件需要按顺序使用 -- datadev: deploy 和 -- datadev: run 两个区段。")
    definition = content[markers[0].end():markers[1].start()].strip()
    body = content[markers[1].end():].strip()
    if not body:
        raise ValueError("缺少可运行的 SQL 或 CALL 入口。")
    if dialect == "mysql":
        if not MYSQL_DEFINITION.fullmatch(definition):
            raise ValueError("MySQL 部署区应只包含一条 CREATE PROCEDURE，用 DELIMITER $$ 或 // 包裹，结尾恢复分号。")
    else:
        nodes = statements(definition, dialect)
        if len(nodes) != 1 or not isinstance(nodes[0], exp.Create) or nodes[0].kind != "PROCEDURE":
            raise ValueError("部署区应只包含一条 CREATE PROCEDURE。")
    return SqlSections(definition, body)


def statements(content: str, dialect: str) -> list[exp.Expression]:
    if EXECUTABLE_COMMENT.search(content):
        raise ValueError("SQL 不得包含可执行版本注释。")
    try:
        return [node for node in parse(BIND.sub(lambda match: "__dd_" + match[1], content), read=dialect)
                if node is not None and not isinstance(node, exp.Semicolon)]
    except SqlglotError as error:
        raise ValueError("无法解析该 SQL 区段。") from error


def sql_tokens(sql: str):
    return SQL_TOKEN.finditer(sql)


def mask_sql_tokens(sql: str) -> str:
    return SQL_TOKEN.sub(lambda match: re.sub(r"[^\n]", " ", match[0]), sql)


def runtime_statement(sql: str, dialect: str) -> exp.Expression:
    nodes = statements(sql, dialect)
    if len(nodes) == 1:
        return nodes[0]
    raise ValueError("海豚任务必须且只能包含一条运行 SQL 或 CALL。")


def runtime_type(sql: str | exp.Expression, dialect: str) -> int:
    command = runtime_statement(sql, dialect) if isinstance(sql, str) else sql
    if command.find(exp.Into):
        raise ValueError("调度入口禁止使用 SELECT INTO，请使用显式 DML 或 CALL。")
    if isinstance(command, exp.Query):
        return 0
    if isinstance(command, (exp.Insert, exp.Update, exp.Delete, exp.Merge)):
        return 1
    if isinstance(command, exp.Command) and command.name.upper() == "CALL":
        return 1
    raise ValueError("海豚任务仅接受一条运行 SQL 或 CALL。请将 DDL、例程定义和多步骤脚本移到部署区或例程内。")


def check_deployment_sql(sql: str, dialect: str, *, routine: bool = False) -> None:
    plain = mask_sql_tokens(sql)
    if EXECUTABLE_COMMENT.search(sql) or re.search(r"\b(?:TRUNCATE|DROP\s+(?:TABLE|DATABASE|SCHEMA))\b", plain, re.I):
        raise ValueError("部署 SQL 包含受限的破坏性操作或可执行注释。")
    texts = [sql]
    if routine:
        # Parse standalone write statements inside the routine, leaving procedural control flow to the database.
        writes = re.finditer(r"(?im)(?:^|;|\b(?:BEGIN|THEN|ELSE|DO)\b)\s*((?:UPDATE|DELETE)\b[^;]*)", plain)
        texts = [sql[match.start(1):match.end(1)] for match in writes]
    for node in (node for text in texts for node in statements(text, dialect)):
        if isinstance(node, (exp.Drop, exp.TruncateTable)):
            raise ValueError("部署 SQL 包含受限的破坏性操作。")
        if isinstance(node, (exp.Update, exp.Delete)):
            where = node.args.get("where")
            predicate = where.this.unnest() if where else None
            if predicate is None or predicate == exp.true() or predicate == exp.EQ(
                this=exp.Literal.number(1), expression=exp.Literal.number(1),
            ):
                raise ValueError("禁止部署没有有效范围条件的 UPDATE 或 DELETE。")


def database_payload(path: str, sql: str, dialect: str, *, fixed: bool, source_tables=()) -> str:
    if not fixed:
        check_deployment_sql(sql, dialect, routine=bool(re.search(r"\bCREATE\s+PROCEDURE\b", sql, re.I)))
        return sql
    if path == "01_ddl.sql":
        nodes = statements(sql, dialect)
        if not nodes or any(not (isinstance(node, exp.Create) and node.kind in {"TABLE", "INDEX"}
                                 or isinstance(node, exp.Comment)) for node in nodes):
            raise ValueError("01_ddl.sql 只允许表、索引及注释定义。")
        for node in nodes:
            if isinstance(node, exp.Create) and node.kind == "TABLE":
                table = node.this.this if isinstance(node.this, exp.Schema) else node.this
                if isinstance(table, exp.Table) and table.name.lower() in source_tables:
                    raise ValueError(f"禁止在部署中重新创建业务源表 {table.name}。")
        return sql.strip()
    if path in {"02_job.sql", "03_dq.sql"}:
        definition = sql_sections(sql, dialect).deploy
        if definition:
            check_deployment_sql(definition, dialect, routine=True)
            return definition
    raise ValueError("该文件无 Bytebase 部署区。")


def sync_readme(result: CodeResult) -> None:
    workflow = result.workflow
    if workflow is None:
        return
    readme = next(file for file in result.files if file.path == "README.md")
    content = README_BLOCK.sub("\n", readme.content).rstrip()

    def parameters(items: list[WorkflowParameter]) -> str:
        return "；".join(f"{item.name}（{item.type}，{item.default if item.default is not None else '待配置'}）"
                         for item in items) or "无"

    names = {task.path: task.name for task in workflow.tasks}
    lines = [
        "<!-- datadev:workflow -->", "## DolphinScheduler 工作流",
        f"- 工作流名称：{workflow.name}",
        f"- Cron：{workflow.cron or '待配置'}，时区：{workflow.timezone or '待配置'}",
        "- 工作流以离线状态提交。调度启用和告警组由工程师在目标环境配置、验证。",
        f"- 全局参数：{parameters(workflow.global_parameters)}",
        "", "| 节点 | 类型 | 运行入口 | 前置节点 | 任务参数 |", "| --- | --- | --- | --- | --- |",
    ]
    for task in workflow.tasks:
        upstream = "、".join(names[path] for path in task.depends_on) or "无"
        fields = [task.name, "SQL", f"{task.path} 运行区", upstream, parameters(task.parameters)]
        lines.append("| " + " | ".join(field.replace("|", r"\|").replace("\n", " ") for field in fields) + " |")
    lines.extend(("", "Bytebase 先发布 01_ddl.sql，再发布 02_job.sql、03_dq.sql 中存在的例程部署区。",
                  "<!-- /datadev:workflow -->"))
    readme.content = f"{content}\n\n" + "\n".join(lines) + "\n"
