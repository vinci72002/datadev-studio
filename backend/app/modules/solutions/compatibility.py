import re

from .schemas import SolutionResult

LEGACY_SCENARIOS = {"full": "initialization", "incremental": "routine", "recompute": "historical_recompute"}


def legacy_node_name(node: dict, source_names: set[str], physical_names: set[str]) -> str:
    node_id = node["id"]
    if node_id in source_names or node_id in physical_names:
        return node_id
    label = node["label"]
    if label.startswith(("读取", "抽取", "加载源")) or node_id.startswith(("read_", "extract_")):
        names = source_names
    elif label.startswith(("写入", "落地", "保存")) or node_id.startswith(("write_", "store_")):
        names = physical_names
    else:
        return "aggregation" if node_id == "aggregate" else node_id
    exact = {name for name in names if node_id.endswith(f"_{name}")}
    mentioned = {
        name for name in names
        if re.search(rf"(?<![a-zA-Z0-9_]){re.escape(name)}(?![a-zA-Z0-9_])", node["description"])
    }
    matches = exact or mentioned
    return next(iter(matches)) if len(matches) == 1 else node_id


def read_saved_result(saved: dict) -> SolutionResult:
    converted = dict(saved)
    architecture = saved["data_architecture"]
    flow = architecture["flow"]
    if any("technical_name" not in node for node in flow["nodes"]):
        source_names = {entry["table"]["name"] for entry in architecture["source_inputs"]}
        physical_names = {table["name"] for table in saved["physical_data_models"]}
        converted["data_architecture"] = {
            **architecture,
            "flow": {**flow, "nodes": [
                node if "technical_name" in node else {
                    **node, "technical_name": legacy_node_name(node, source_names, physical_names),
                }
                for node in flow["nodes"]
            ]},
        }
    converted["assumptions_and_risks"] = [
        item if "id" in item else {
            "id": f"A{index:02d}",
            "open_question": "；".join(item["missing_conditions"]) or "旧版未单列待确认事项。",
            "adopted_approach": item["assumption"],
            "potential_impact": item["risk"],
            "risk_level": None,
        }
        for index, item in enumerate(saved["assumptions_and_risks"], 1)
    ]
    if isinstance(saved["processing_design"], dict):
        return SolutionResult.model_validate(converted)

    legacy_operations = converted.pop("orchestration_and_operations", None)
    if legacy_operations is not None:
        converted.update(
            orchestration_design={
                "flow": legacy_operations["flow"],
                "schedule": legacy_operations["schedule"],
                "tasks": [],
            },
            data_quality_and_operations={
                "quality_checks": legacy_operations["quality_checks"],
                "reconciliation": [],
                "monitoring": legacy_operations["monitoring"],
                "alerts": legacy_operations["alerts"],
                "recovery": [],
            },
            testing_and_acceptance={
                "environment": None, "data_preparation": [], "scenarios": [], "acceptance_criteria": [],
            },
            deployment_and_rollback={
                "prerequisites": [], "deployment_steps": [], "verification": [], "rollback_steps": [],
            },
        )

    overview = saved["solution_overview"]
    scenarios = saved["processing_design"]
    mechanisms = {}
    for field in ("write_strategy", "transaction_boundary", "concurrency_control", "failure_rollback"):
        values = {item[field] for item in scenarios if item.get(field)}
        mechanisms[field] = (
            None if not values else
            next(iter(values)) if len(values) == 1 else
            "旧版方案按场景使用不同描述，待重新生成统一设计。"
        )
    for mode in ("idempotency", "recovery"):
        mechanisms[mode] = next(
            (item["design"] for item in scenarios if item["mode"] == mode and item["status"] != "not_applicable"),
            None,
        )

    converted.update(
        solution_overview={
            "background": overview.get("background"),
            "objectives": overview.get("goals", []),
            "solution_summary": overview["summary"],
        },
        technology_selection=[{"basis": None, "conditions": [], **item} for item in saved["technology_selection"]],
        processing_design={
            "field_calculations": [],
            "scenarios": [
                {"mode": LEGACY_SCENARIOS[item["mode"]], "status": item["status"],
                 "design": item["design"], "conditions": item["conditions"]}
                for item in scenarios if item["mode"] in LEGACY_SCENARIOS
            ],
            "common_mechanisms": mechanisms,
        },
    )
    return SolutionResult.model_validate(converted)
