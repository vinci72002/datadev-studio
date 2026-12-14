import re
from collections import defaultdict

from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from .artifacts import BIND, JOB_FILES, mask_sql_tokens, runtime_statement, runtime_type, sql_sections, sql_tokens
from .schemas import CodeResult, ReviewFinding

INVALID_BIND = re.compile(r"(?<![:\w]):[A-Za-z_]\w*|!\{|\.\$\{")
EQUALITY_OPERATORS = (exp.EQ, exp.GT, exp.GTE, exp.LT, exp.LTE)


def review_delivery(result: CodeResult, inputs: dict) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    metadata = inputs["database_metadata"]
    sources = {table["name"].lower(): table for table in metadata["tables"]}
    models = {table["name"].split(".")[-1].lower(): table
              for table in inputs["implementation"]["physical_data_models"]}
    dialect = sql_dialect(inputs)
    scopes = {}

    for file in result.files:
        if file.path not in JOB_FILES:
            continue

        def add(rule, suggestion, *, line=None, severity="error"):
            finding = ReviewFinding(path=file.path, rule=rule, suggestion=suggestion, line=line,
                                    severity=severity, blocking=severity == "error")
            if finding not in findings:
                findings.append(finding)

        offset = 0
        try:
            section = sql_sections(file.content, dialect)
            offset = file.content.count("\n", 0, file.content.rfind(section.run))
            if section.deploy:
                add("例程验证", "在目标版本数据库验证例程体、权限和异常分支。", severity="environment")
            if result.workflow:
                task = next(task for task in result.workflow.tasks if task.path == file.path)
                names = {p.name for p in [*result.workflow.global_parameters, *task.parameters]}
                check_bindings(section.run, names, offset, add)
            node = runtime_statement(section.run, dialect)
            runtime_type(node, dialect)
        except ValueError as error:
            cause = error.__cause__
            entry = next(iter(getattr(cause, "errors", [])), {})
            line = int(entry.get("line") or 1) + offset
            add("SQL 语法或执行入口", str(error), line=line)
            continue

        if file.path == "03_dq.sql":
            if section.deploy or not isinstance(node, exp.Query):
                add("DQ 模板", "基础 DQ 应使用一条只读查询，直接返回检查结果。", severity="risk")
            elif node.named_selects != ["check_name", "failed_count"]:
                add("DQ 输出", "请显式返回 check_name 和 failed_count 两列。failed_count 为 0 表示通过。",
                    severity="risk")

        def line(identifier):
            meta = getattr(identifier, "meta", {})
            return offset + meta.get("line", 1)

        for function in node.find_all(exp.Anonymous):
            add("函数兼容性", f"请核实目标数据库版本支持函数 {function.name}。",
                line=line(function), severity="environment")

        for scope in traverse_scope(node):
            actual = {alias: target for alias, target in scope.sources.items() if isinstance(target, exp.Table)}
            for table in actual.values():
                if table.name.lower() not in sources.keys() | models.keys() and table.db.lower() not in {
                    "information_schema", "pg_catalog",
                }:
                    add("表名", f"请核实目标环境存在表 {table.sql(dialect=dialect)}。",
                        line=line(table.this), severity="environment")
            columns = {alias: sources.get(table.name.lower()) or models.get(table.name.lower())
                       for alias, table in actual.items()}
            for column in scope.columns:
                if column.is_star:
                    continue
                alias = column.table
                if not alias and len(scope.sources) == len(actual) == 1 and not scope.is_subquery:
                    if column.name in scope.expression.named_selects:
                        continue
                    alias = next(iter(actual))
                if alias and alias not in scope.sources and not scope.is_subquery:
                    # Nested queries may reference a table alias in an outer scope.
                    if scope.parent is None:
                        add("表别名", f"当前查询未声明别名 {alias}。", line=line(column.this))
                    continue
                table = columns.get(alias)
                if table is None:
                    continue
                fields = table.get("columns", table.get("fields", []))
                if fields and column.name.lower() not in {field["name"].lower() for field in fields}:
                    add("字段名", f"核对 {column.sql(dialect=dialect)} 是否存在于表 {table['name']}。",
                        line=line(column.this),
                        severity="risk" if actual[alias].db or table["name"].lower() not in sources else "error")
            compare_filters(scope, actual, sources, scopes, file.path)

        if isinstance(node, exp.Insert) and isinstance(node.this, exp.Schema):
            columns = node.this.expressions
            names = [column.name.lower() for column in columns]
            if len(set(names)) != len(names):
                add("写入列", "移除 INSERT 列清单中的重复列。", line=line(columns[0]))
            query = node.expression
            if isinstance(query, exp.Select) and not any(item.is_star for item in query.expressions):
                if len(columns) != len(query.expressions):
                    add("写入列", "INSERT 列数与 SELECT 输出列数不同，请对齐列清单。", line=line(columns[0]))

    for (table, column, op), filters in scopes.items():
        job, dq = (filters.get(path, set()) for path in JOB_FILES)
        if len(job) == len(dq) == 1 and job != dq:
            findings.append(ReviewFinding(
                path="03_dq.sql", rule="Job 与 DQ 口径",
                suggestion=f"{table}.{column} 的 {op} 比较值不同，请核对统计或对账范围是否一致。",
                severity="risk", blocking=False,
            ))
    return findings


def check_bindings(sql, names, offset, add):
    for token in sql_tokens(sql):
        if token.group().startswith(("--", "/*", "#")):
            continue
        if BIND.search(token.group()):
            add("海豚参数绑定", "使用裸 ${name} 值绑定，移除引号。", line=offset + sql.count("\n", 0, token.start()) + 1)
    plain = mask_sql_tokens(sql)
    for match in INVALID_BIND.finditer(plain):
        add("海豚参数绑定", "使用裸 ${name} 值绑定。", line=offset + sql.count("\n", 0, match.start()) + 1)
    for match in BIND.finditer(plain):
        if match[1] not in names:
            add("海豚参数绑定", f"声明工作流或任务参数 {match[1]}。", line=offset + sql.count("\n", 0, match.start()) + 1)


def compare_filters(scope, actual, sources, scopes, path):
    where = scope.expression.args.get("where")
    if where is None or len(scope.sources) != 1 or len(actual) != 1:
        return
    table = next(iter(actual.values())).name.lower()
    if table not in sources:
        return
    for term in where.this.flatten() if isinstance(where.this, exp.And) else [where.this]:
        term = term.unnest()
        if isinstance(term, EQUALITY_OPERATORS) and isinstance(term.left, exp.Column):
            if isinstance(term.right, exp.Literal):
                scopes.setdefault((table, term.left.name, term.key), defaultdict(set))[path].add(
                    (term.right.this, term.right.is_string)
                )


def sql_dialect(inputs: dict) -> str:
    engines = inputs["implementation"]["technology"]["engines"]
    for key in ("target_storage", "compute_engine"):
        selected = str(engines.get(key) or "").lower()
        if "mysql" in selected:
            return "mysql"
        if "postgres" in selected:
            return "postgres"
    return inputs["database_metadata"]["dialect"]
