import hashlib
import json

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError

from app.integrations.platforms.technical_rules import platform_reference
from app.integrations.llm.deepseek import MAX_OUTPUT_TOKENS
from app.modules.requirements.context import PROMPTS, SourceContext
from app.modules.solutions.schemas import SolutionParameters, SolutionResult
from app.modules.solutions.service import document_engines
from app.modules.sources.ddl import metadata_ddl

CONTRACT_VERSION = "2"
PLATFORM_REFERENCE_VERSION = "1"
REVIEW_VERSION = "5"


def compact_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def build_implementation_context(
    solution: SolutionResult, parameters: SolutionParameters | None = None,
) -> dict:
    parameters = parameters or SolutionParameters()
    return {
        "technology": {
            "engines": document_engines(solution, parameters, stale=False),
            "technical_constraints": parameters.constraints,
            "conditions": [
                {"component": choice.component, "conditions": list(dict.fromkeys(choice.conditions))}
                for choice in solution.technology_selection if choice.conditions
            ],
        },
        "data_architecture": solution.data_architecture.model_dump(),
        "physical_data_models": [table.model_dump() for table in solution.physical_data_models],
        "processing_design": solution.processing_design.model_dump(),
        "orchestration_design": solution.orchestration_design.model_dump(
            exclude={"flow"} if solution.orchestration_design.tasks else set(),
        ),
        "data_quality_and_operations": solution.data_quality_and_operations.model_dump(),
        "testing_and_acceptance": solution.testing_and_acceptance.model_dump(
            exclude={"scenarios": {"__all__": {"actual_result"}}},
        ),
        "deployment_and_rollback": solution.deployment_and_rollback.model_dump(),
        "assumptions_and_risks": [risk.model_dump() for risk in solution.assumptions_and_risks],
    }


def implementation_inputs(
    sources: SourceContext, implementation: dict, confirmed_decisions: tuple[str, ...] = (),
) -> dict:
    return {
        "document": sources.document,
        "database_metadata": {
            "ddl_supplements": ddl_supplements(sources),
            "dialect": sources.dialect,
            "tables": [table.model_dump() for table in sources.tables],
        },
        "implementation": implementation,
        "confirmed_decisions": list(confirmed_decisions),
    }


def ddl_supplements(sources: SourceContext) -> list[dict]:
    try:
        statements = parse(metadata_ddl(sources.ddl, sources.dialect), read=sources.dialect)
    except SqlglotError:
        return [{"unparsed_ddl": sources.ddl}]
    supplements = []
    known = {(table.database_name or "", table.schema_name or "", table.name) for table in sources.tables}
    for statement in statements:
        if statement is None:
            continue
        schema = statement.this if isinstance(statement, exp.Create) else None
        if not isinstance(schema, exp.Schema) or not isinstance(schema.this, exp.Table):
            supplements.append({"ddl": statement.sql(dialect=sources.dialect)})
            continue
        table = schema.this
        if (table.catalog, table.db, table.name) not in known:
            supplements.append({"ddl": statement.sql(dialect=sources.dialect)})
            continue
        constraints = {}
        extras = []
        for item in schema.expressions:
            if isinstance(item, exp.ColumnDef):
                sql = [constraint.sql(dialect=sources.dialect) for constraint in item.constraints
                       if not isinstance(constraint.kind, (exp.PrimaryKeyColumnConstraint, exp.CommentColumnConstraint))]
                if sql:
                    constraints[item.name] = sql
            elif not isinstance(item, exp.PrimaryKey):
                extras.append(item.sql(dialect=sources.dialect))
        ordered_key = next((item.sql(dialect=sources.dialect) for item in schema.expressions
                            if isinstance(item, exp.PrimaryKey)), None)
        if constraints or extras or ordered_key or statement.args.get("properties"):
            properties = statement.args.get("properties")
            supplements.append({"table": table.sql(dialect=sources.dialect), "column_constraints": constraints,
                                "table_constraints": extras, "primary_key_order": ordered_key,
                                "table_properties": properties.sql(dialect=sources.dialect) if properties else None})
    return supplements


def implementation_fingerprint(inputs: dict) -> str:
    return hashlib.sha256(compact_json(inputs).encode("utf-8")).hexdigest()


def code_messages(inputs: dict) -> tuple[str, str, dict]:
    system = (PROMPTS / "system.md").read_text(encoding="utf-8")
    prompt = (PROMPTS / "code_generation.md").read_text(encoding="utf-8")
    reference = platform_reference(inputs["implementation"]["technology"]["engines"], inputs["database_metadata"]["dialect"])
    implementation = inputs["implementation"]
    tables = implementation["physical_data_models"]
    processing = implementation["processing_design"]
    orchestration = implementation["orchestration_design"]
    quality = implementation["data_quality_and_operations"]
    estimated = (750 + 160 * len(tables) + 24 * sum(len(table["fields"]) for table in tables)
                 + 90 * len(processing["field_calculations"]) + 180 * len(processing["scenarios"])
                 + 130 * len(orchestration["tasks"]) + 90 * len(quality["quality_checks"]))
    sizing = {"estimated_output_tokens": estimated, "max_output_tokens": MAX_OUTPUT_TOKENS,
              "budget_risk": estimated >= MAX_OUTPUT_TOKENS * 0.8}
    inputs = {**inputs, "platform_reference": reference, "output_sizing": sizing}
    metadata = {
        "prompt_version": hashlib.sha256((system + "\n" + prompt).encode("utf-8")).hexdigest(),
        "contract_version": CONTRACT_VERSION,
        "platform_reference_version": PLATFORM_REFERENCE_VERSION,
        "review_version": REVIEW_VERSION,
        **sizing,
    }
    return system, f"{prompt}\n\n项目输入 JSON：\n{compact_json(inputs)}", metadata
