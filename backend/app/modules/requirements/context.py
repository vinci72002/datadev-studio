import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError

from app.modules.sources.models import ProjectSources
from app.modules.sources.ddl import metadata_ddl
from app.modules.sources.schemas import TableMetadata

from .schemas import Evidence, Stage1Result, TableRef
from .stage_2_schema import Stage2Result

PROMPTS = Path(__file__).resolve().parents[3] / "prompts"
MAX_EXCERPT_LENGTH = 120
CREATE_TABLE_PREFIX = re.compile(
    r"^CREATE\s+(?:(?:OR\s+REPLACE|TEMP(?:ORARY)?|UNLOGGED|EXTERNAL)\s+)*TABLE\b",
    re.IGNORECASE,
)


def is_complete_table_ddl(excerpt: str, dialect: str) -> bool:
    if not CREATE_TABLE_PREFIX.match(excerpt.strip()) or ")" not in excerpt:
        return False
    try:
        statement = parse_one(metadata_ddl(excerpt, dialect), read=dialect)
    except SqlglotError:
        return False
    return isinstance(statement, exp.Create) and isinstance(statement.this, exp.Schema)


@dataclass(frozen=True)
class SourceContext:
    document: str
    ddl: str
    tables: list[TableMetadata]
    dialect: str
    fingerprint: str

    def messages(
        self, prompt: str, result_schema: type[BaseModel], stage_2_reference: dict | None = None
    ) -> tuple[str, str]:
        system = (PROMPTS / "requirements_system.md").read_text(encoding="utf-8")
        stage = (PROMPTS / prompt).read_text(encoding="utf-8")
        schema = json.dumps(result_schema.model_json_schema(), ensure_ascii=False)
        inputs = {
            "document": self.document,
            "ddl": self.ddl,
            "dialect": self.dialect,
            "tables": [table.model_dump() for table in self.tables],
        }
        if stage_2_reference is not None:
            inputs["stage_2_reference"] = stage_2_reference
        context = json.dumps(inputs, ensure_ascii=False)
        return system, f"{stage}\n\n输出 JSON Schema：\n{schema}\n\n项目输入 JSON：\n{context}"

    def columns_for(self, ref: TableRef):
        key = (ref.database_name, ref.schema_name, ref.name)
        for table in self.tables:
            if (table.database_name, table.schema_name, table.name) == key:
                return table.columns
        raise ValueError("模型输出引用了元数据中不存在的源表。")

    def validate_result(self, result: Stage1Result) -> None:
        sources = result.data_sources
        evidence = list(result.business_overview.evidence)
        for item in sources.tables:
            columns = self.columns_for(item.table)
            if set(item.fields).difference(column.name for column in columns):
                raise ValueError("模型输出引用了元数据中不存在的字段。")
            if set(item.primary_key) != {column.name for column in columns if column.primary_key}:
                raise ValueError("模型输出的主键与已保存元数据不符。")
            evidence.extend(item.evidence)
        for relationship in sources.relationships:
            left = {column.name for column in self.columns_for(relationship.left_table)}
            right = {column.name for column in self.columns_for(relationship.right_table)}
            if any(pair.left_field not in left or pair.right_field not in right for pair in relationship.column_pairs):
                raise ValueError("模型输出使用了不存在的关联字段。")
            evidence.extend(relationship.evidence)
        self.validate_evidence(evidence)

    def validate_evidence(self, evidence: list[Evidence]) -> None:
        for item in evidence:
            self.verify_excerpt(item)

    def verify_excerpt(self, item: Evidence, *, normalize_whitespace: bool = False) -> None:
        source = self.document if item.source == "document" else self.ddl
        excerpt = item.excerpt
        if normalize_whitespace and excerpt.strip() and excerpt not in source:
            pattern = r"\s+".join(map(re.escape, excerpt.split()))
            match = re.search(pattern, source)
            if match:
                excerpt = match.group()
        if not excerpt.strip() or excerpt not in source:
            raise ValueError("模型给出的原文依据无法在已保存资料中核验。")
        if len(excerpt) > MAX_EXCERPT_LENGTH or (
            item.source == "ddl"
            and (excerpt.strip() == self.ddl.strip() or is_complete_table_ddl(excerpt, self.dialect))
        ):
            raise ValueError("模型给出的原文依据过长或包含完整建表语句，请使用必要的短片段。")
        if normalize_whitespace:
            item.excerpt = excerpt


def compact_stage_2_reference(result: dict) -> dict:
    modeling = Stage2Result.model_validate(result)
    return {
        "target_data_models": [
            {
                "name": table.name,
                "grain": table.grain,
                "unique_key": table.unique_key,
                "specified": [key for key in table.specified if key != "purpose"],
                "fields": [field.model_dump(exclude={"evidence"}) for field in table.fields],
            }
            for table in modeling.target_data_models
        ],
        "mapping_and_calculation": {
            "tables": [
                {
                    "target_table": table.target_table,
                    "table_rules": [rule.model_dump(exclude={"evidence"}) for rule in table.table_rules],
                    "field_mappings": [mapping.model_dump(exclude={"evidence"}) for mapping in table.field_mappings],
                    "open_questions": table.open_questions,
                }
                for table in modeling.mapping_and_calculation.tables
            ],
            "open_questions": modeling.mapping_and_calculation.open_questions,
        },
    }


def current_fingerprint(sources: ProjectSources | None) -> str | None:
    if not sources or not sources.document_text or not sources.ddl_text:
        return None

    # Save timestamps distinguish a replaced source from an earlier identical copy.
    snapshot = json.dumps([
        sources.document_text, sources.ddl_text, sources.ddl_dialect, sources.ddl_tables,
        str(sources.document_updated_at), str(sources.ddl_updated_at),
    ], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(snapshot.encode()).hexdigest()


def build_context(sources: ProjectSources | None) -> SourceContext | None:
    fingerprint = current_fingerprint(sources)
    if sources is None or fingerprint is None:
        return None
    return SourceContext(
        sources.document_text, sources.ddl_text,
        [TableMetadata.model_validate(table) for table in sources.ddl_tables],
        sources.ddl_dialect, fingerprint,
    )
