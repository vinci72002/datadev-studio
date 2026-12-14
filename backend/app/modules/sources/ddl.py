import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.tokens import TokenType

from .schemas import ColumnMetadata, Dialect, TableMetadata


def parse_ddl(text: str, dialect: Dialect) -> list[TableMetadata]:
    try:
        statements = [
            normalize_identifiers(statement, dialect=dialect)
            for statement in sqlglot.parse(metadata_ddl(text, dialect), read=dialect)
            if statement is not None and not isinstance(statement, exp.Semicolon)
        ]
    except (SqlglotError, RecursionError) as exc:
        raise ValueError("无法解析 SQL DDL，请检查语法和所选方言。") from exc

    tables: dict[tuple[str, ...], TableMetadata] = {}
    for statement in statements:
        if isinstance(statement, exp.Create) and statement.kind == "TABLE":
            table, metadata = read_table(statement, dialect)
            key = tuple(part.name for part in table.parts)
            if key in tables:
                raise ValueError(f"DDL 重复定义了表 {'.'.join(key)}。")
            tables[key] = metadata
        elif isinstance(statement, exp.Comment) and statement.args.get("kind") in ("COLUMN", "TABLE"):
            continue
        elif isinstance(statement, exp.Alter) and statement.args.get("kind") == "TABLE":
            continue
        elif isinstance(statement, exp.Create) and statement.kind == "INDEX":
            continue
        else:
            raise ValueError("请提供建表 DDL。支持 CREATE TABLE、CREATE INDEX、COMMENT 和添加主键的 ALTER TABLE。")

    if not tables:
        raise ValueError("DDL 至少需要一条包含字段定义的 CREATE TABLE。")

    for statement in statements:
        if isinstance(statement, exp.Comment) and statement.args.get("kind") == "COLUMN":
            column = statement.this
            key = tuple(part.name for part in column.parts[:-1])
            table = require_table(tables, key)
            target = next((field for field in table.columns if field.name == column.name), None)
            comment = statement.args.get("expression")
            if target is None or not isinstance(comment, exp.Literal) or not comment.is_string:
                raise ValueError("字段注释必须指向已定义的字段，并使用字符串。")
            target.comment = comment.this
        elif isinstance(statement, exp.Alter):
            actions = statement.args.get("actions") or []
            if not actions or any(not isinstance(action, exp.AddConstraint) for action in actions):
                raise ValueError("ALTER TABLE 仅支持添加主键，请把字段定义写在 CREATE TABLE 中。")
            keys = []
            for action in actions:
                for constraint in action.expressions:
                    primary_keys = primary_key_nodes(constraint)
                    if not primary_keys:
                        raise ValueError("ALTER TABLE 仅支持添加主键。")
                    keys.extend(primary_keys)
            table = require_table(tables, tuple(part.name for part in statement.this.parts))
            mark_primary_key(table.columns, keys)

    return list(tables.values())



# Physical storage options emitted by OceanBase SHOW CREATE TABLE in MySQL mode.
OCEANBASE_OPTIONS = {
    "ORGANIZATION": {"INDEX", "HEAP"},
    "REPLICA_NUM": None,
    "BLOCK_SIZE": None,
    "TABLET_SIZE": None,
    "PCTFREE": None,
    "USE_BLOOM_FILTER": {"TRUE", "FALSE"},
    "ENABLE_MACRO_BLOCK_BLOOM_FILTER": {"TRUE", "FALSE"},
}


def metadata_ddl(text: str, dialect: Dialect) -> str:
    if dialect != "mysql" or not any(option in text.upper() for option in OCEANBASE_OPTIONS):
        return text
    tokens = sqlglot.tokenize(text, read="mysql")
    removed = []
    depth = 0
    create_table = False
    first = 0
    for i, token in enumerate(tokens):
        if token.token_type == TokenType.SEMICOLON and depth == 0:
            first = i + 1
            create_table = False
        if i == first:
            create_table = [item.text.upper() for item in tokens[i:i + 2]] == ["CREATE", "TABLE"]
        if token.token_type == TokenType.L_PAREN:
            depth += 1
        elif token.token_type == TokenType.R_PAREN:
            depth -= 1
        if not create_table or token.token_type in {TokenType.STRING, TokenType.IDENTIFIER}:
            continue
        name = token.text.upper()
        if depth == 0 and name in OCEANBASE_OPTIONS:
            j = i + 1
            if j < len(tokens) and tokens[j].token_type == TokenType.EQ:
                j += 1
            if j >= len(tokens):
                continue
            value = tokens[j]
            choices = OCEANBASE_OPTIONS[name]
            if (choices is None and value.token_type == TokenType.NUMBER or
                    choices and value.token_type not in {TokenType.STRING, TokenType.IDENTIFIER}
                    and value.text.upper() in choices):
                removed.append((token.start, value.end + 1))
        elif depth == 1 and name in {"BLOCK_SIZE", "LOCAL", "GLOBAL"}:
            if i and tokens[i - 1].token_type == TokenType.R_PAREN:
                j = i
                if name == "BLOCK_SIZE":
                    j += 1
                    if j < len(tokens) and tokens[j].token_type == TokenType.EQ:
                        j += 1
                    if j >= len(tokens) or tokens[j].token_type != TokenType.NUMBER:
                        continue
                    if j + 1 < len(tokens) and tokens[j + 1].text.upper() in {"LOCAL", "GLOBAL"}:
                        j += 1
                if j + 1 < len(tokens) and tokens[j + 1].token_type in {TokenType.COMMA, TokenType.R_PAREN}:
                    removed.append((token.start, tokens[j].end + 1))
    for start, end in reversed(removed):
        text = text[:start] + " " + text[end:]
    return text

def read_table(statement: exp.Create, dialect: Dialect) -> tuple[exp.Table, TableMetadata]:
    schema = statement.this
    if not isinstance(schema, exp.Schema) or not isinstance(schema.this, exp.Table):
        raise ValueError("CREATE TABLE 必须包含明确的字段定义。")
    table = schema.this
    if table.catalog:
        raise ValueError("请使用表名或限定名 schema.表名。")
    columns = []
    primary_keys = []
    for item in schema.expressions:
        if not isinstance(item, exp.ColumnDef):
            primary_keys.extend(primary_key_nodes(item))
            continue
        if not isinstance(item.kind, exp.DataType):
            raise ValueError(f"字段 {item.name} 缺少数据类型。")
        constraints = [constraint.kind for constraint in item.constraints]
        comment = next((entry.this.name for entry in constraints
                        if isinstance(entry, exp.CommentColumnConstraint)), None)
        columns.append(ColumnMetadata(
            name=item.name,
            data_type=item.kind.sql(dialect=dialect),
            primary_key=any(isinstance(entry, exp.PrimaryKeyColumnConstraint) for entry in constraints),
            comment=comment,
        ))
    if not columns or len({column.name for column in columns}) != len(columns):
        raise ValueError(f"表 {table.name} 必须包含互不重复的字段。")
    mark_primary_key(columns, primary_keys)
    return table, TableMetadata(
        name=table.name,
        schema_name=(table.db or None) if dialect == "postgres" else None,
        database_name=(table.db or None) if dialect == "mysql" else None,
        columns=columns,
    )


def primary_key_nodes(constraint: exp.Expr) -> list[exp.PrimaryKey]:
    if isinstance(constraint, exp.PrimaryKey):
        return [constraint]
    if isinstance(constraint, exp.Constraint):
        return [item for item in constraint.expressions if isinstance(item, exp.PrimaryKey)]
    return []


def mark_primary_key(columns: list[ColumnMetadata], keys: list[exp.PrimaryKey]) -> None:
    names = {field.name for key in keys for field in key.expressions}
    if names.difference(column.name for column in columns):
        raise ValueError("主键引用了未定义的字段。")
    for column in columns:
        if column.name in names:
            column.primary_key = True


def require_table(
    tables: dict[tuple[str, ...], TableMetadata], key: tuple[str, ...]
) -> TableMetadata:
    if key in tables:
        return tables[key]
    raise ValueError(f"DDL 引用了未定义的表 {'.'.join(key)}。")
