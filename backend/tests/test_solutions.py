import json

import pytest

from app.integrations.llm import deepseek
from app.modules.requirements.context import PROMPTS
from app.modules.solutions.schemas import SolutionDraft
from app.modules.solutions.validation import assemble_solution

from test_requirements import DDL, DOCUMENT, analysis_project
from test_stage_2_requirements import complete_stage_1, completion
from test_stage_3_requirements import complete_stage_2
from test_stage_4_requirements import complete_stage_3, stage_4_payload


def solution_draft_payload():
    prompt = (PROMPTS / "technical_solution.md").read_text(encoding="utf-8")
    payload = json.loads(prompt.split("```json", 1)[1].split("```", 1)[0])
    inlet = payload["data_architecture"]["source_inputs"][0]
    inlet["table"]["name"] = "orders"
    inlet["fields"] = ["id", "gross"]
    architecture = payload["data_architecture"]["flow"]
    architecture["nodes"][0]["table_name"] = "orders"
    architecture["nodes"].extend([
        {"id": "aggregation", "label": "聚合计算", "description": "汇总订单金额",
         "kind": "process", "table_name": None},
        {"id": "store", "label": "写入日报", "description": "记录统计结果",
         "kind": "physical_table", "table_name": payload["physical_data_models"][0]["name"]},
    ])
    architecture["edges"].extend([
        {"source": "read", "target": "aggregation", "label": "业务统计"},
        {"source": "aggregation", "target": "store", "label": None},
    ])
    payload["orchestration_design"]["tasks"].insert(0, {
        "id": "publish", "name": "发布日报", "task_type": "发布", "schedule": None,
        "dependencies": ["check"], "parameters": [],
    })
    return payload


def solution_payload():
    return assemble_solution(SolutionDraft.model_validate(solution_draft_payload())).model_dump(mode="json")


@pytest.mark.parametrize("count", [0, 2])
def test_solution_assigns_assumption_ids_and_accepts_empty_list(count):
    payload = solution_draft_payload()
    payload["assumptions_and_risks"] *= count
    draft = SolutionDraft.model_validate(payload)

    risks = assemble_solution(draft).assumptions_and_risks

    assert [risk.id for risk in risks] == ["A01", "A02"][:count]
    assert all(risk.risk_level == "high" for risk in risks)


def complete_stage_4(client, path, monkeypatch):
    monkeypatch.setattr(deepseek, "complete", lambda *args: completion(stage_4_payload()))
    result = client.post(path + "/requirements/stage-4").json()
    assert result["run"]["status"] == "succeeded"
    assert result["result"]["risks_and_open_questions"][0]["blocks_design"] is True


def complete_analyses(client, path, monkeypatch):
    complete_stage_1(client, path, monkeypatch)
    complete_stage_2(client, path, monkeypatch)
    complete_stage_3(client, path, monkeypatch)
    complete_stage_4(client, path, monkeypatch)


def test_solution_uses_compact_context_once_and_persists_result(analysis_project, monkeypatch):
    client, path = analysis_project
    url = path + "/solution"
    assert client.get(url).json()["analyses_ready"] is False
    assert client.post(url + "/generate").status_code == 409
    saved = client.put(url + "/parameters", json={"compute_engine": " PostgreSQL ", "scheduler": ""}).json()
    assert saved["parameters"]["compute_engine"] == "PostgreSQL"
    assert saved["parameters"]["scheduler"] is None and saved["run"] is None
    complete_analyses(client, path, monkeypatch)
    calls = []

    def mock(model, api_key, system, user, *, schema, function_name):
        calls.append(user)
        instructions, input_json = user.split("项目输入 JSON：\n", 1)
        inputs = json.loads(input_json)
        assert function_name == "generate_solution" and "输出 JSON Schema" not in instructions
        strict = deepseek.strict_function_schema(schema)
        assert "data_architecture" in strict["required"]
        def assert_strict_objects(value):
            if isinstance(value, list):
                for item in value:
                    assert_strict_objects(item)
            elif isinstance(value, dict):
                if value.get("type") == "object":
                    assert value["additionalProperties"] is False
                    assert set(value["required"]) == set(value["properties"])
                for item in value.values():
                    assert_strict_objects(item)
        assert_strict_objects(strict)
        assert strict["properties"]["testing_and_acceptance"]["properties"]["scenarios"]["items"]["properties"]["actual_result"]["enum"] == ["pending"]
        assert set(schema["$defs"]["OrchestrationDraft"]["properties"]) == {"schedule", "tasks"}
        assert "execution_order" not in schema["$defs"]["OrchestrationTaskDraft"]["properties"]
        assert set(inputs) == {
            "document", "database_metadata", "confirmed_decisions", "stage_2_reference",
            "stage_3_reference", "stage_4_reference", "technical_parameters", "platform_reference",
        }
        assert inputs["document"] == DOCUMENT and inputs["database_metadata"]["ddl"] == DDL
        assert inputs["confirmed_decisions"] == []
        assert inputs["technical_parameters"] == {"compute_engine": "PostgreSQL"}
        assert inputs["stage_4_reference"]["risks_and_open_questions"][0]["blocks_design"]
        assert '"evidence"' not in input_json and '"run"' not in input_json
        return completion(solution_draft_payload())

    monkeypatch.setattr(deepseek, "complete_structured", mock)
    response = client.post(url + "/generate")
    assert response.status_code == 200, response.text
    view = response.json()
    assert len(calls) == 1 and view["run"]["status"] == "succeeded"
    assert view["run"]["input_tokens"] == 800 and view["run"]["output_tokens"] == 450
    assert view["result"] == solution_payload() and not view["stale"]
    orchestration = view["result"]["orchestration_design"]
    assert [task["id"] for task in orchestration["tasks"]] == ["check", "publish"]
    assert [task["execution_order"] for task in orchestration["tasks"]] == [1, 2]
    assert orchestration["flow"]["edges"] == [{"source": "check", "target": "publish", "label": None}]
    assert client.get(url).json() == view


def test_solution_preserves_previous_result_on_failure_and_replaces_on_success(analysis_project, monkeypatch):
    client, path = analysis_project
    url = path + "/solution"
    complete_analyses(client, path, monkeypatch)
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(solution_draft_payload()))
    saved = client.post(url + "/generate").json()

    def invalid(*args, **kwargs):
        running = client.get(url).json()
        assert running["run"]["status"] == "running" and running["result"] == saved["result"]
        assert client.post(url + "/generate").status_code == 409
        return completion({"invalid": True})

    monkeypatch.setattr(deepseek, "complete_structured", invalid)
    failed = client.post(url + "/generate").json()
    assert failed["run"]["status"] == "failed"
    assert failed["result"] == saved["result"] and failed["result_at"] == saved["result_at"]
    assert not failed["stale"]

    payload = solution_draft_payload()
    payload["solution_overview"]["solution_summary"] = "第二版方案"
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(payload))
    expected = assemble_solution(SolutionDraft.model_validate(payload)).model_dump(mode="json")
    assert client.post(url + "/generate").json()["result"] == expected

    edited = client.put(url + "/parameters", json={"target_storage": "MySQL"}).json()
    assert edited["stale"] and edited["result"] == expected
    assert client.get(url).json()["parameters"]["target_storage"] == "MySQL"

    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(payload))
    assert not client.post(url + "/generate").json()["stale"]
    complete_stage_4(client, path, monkeypatch)
    assert client.get(url).json()["stale"]
    assert client.put(path + "/sources/document", json={"text": DOCUMENT + "变更"}).status_code == 200
    assert not client.get(url).json()["analyses_ready"]


def test_solution_discards_response_if_parameters_change_mid_run(analysis_project, monkeypatch):
    client, path = analysis_project
    url = path + "/solution"
    complete_analyses(client, path, monkeypatch)
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(solution_draft_payload()))
    initial = client.post(url + "/generate").json()

    def changed(*args, **kwargs):
        response = client.put(url + "/parameters", json={"scheduler": "Airflow"})
        assert response.status_code == 200 and response.json()["stale"]
        return completion(solution_draft_payload())

    monkeypatch.setattr(deepseek, "complete_structured", changed)
    view = client.post(url + "/generate").json()
    assert view["run"]["status"] == "failed" and "技术参数已更新" in view["run"]["error"]
    assert view["stale"] and view["result_at"] == initial["result_at"]


@pytest.mark.parametrize(("case", "error"), [
    ("cycle", "循环依赖"), ("source", "不存在的源字段"), ("index", "引用本表"),
    ("bad_dependency", "不存在的节点"), ("task_cycle", "循环依赖"), ("scenario", "自测须覆盖"), ("fake_result", "actual_result"),
    ("calculation_source", "核心计算引用了"), ("basis", "已知环境或 AI 推荐"),
    ("calculation_table", "missing_table.day 引用了未定义的目标表"),
    ("calculation_field", "未定义的目标字段 example_daily.missing_field"),
    ("calculation_conflict", "example_daily.day 有多条不同定义"),
    ("undefined_architecture_table", "引用了未定义的源表或物理表"),
    ("english_only_architecture_label", "须使用单行中文业务动作"),
])
def test_solution_rejects_unrenderable_or_ungrounded_results(analysis_project, monkeypatch, case, error):
    client, path = analysis_project
    complete_analyses(client, path, monkeypatch)
    payload = solution_draft_payload()
    if case == "cycle":
        payload["data_architecture"]["flow"]["edges"].append({"source": "store", "target": "read", "label": None})
    elif case == "source":
        payload["data_architecture"]["source_inputs"][0]["fields"].append("not_present")
    elif case == "undefined_architecture_table":
        payload["data_architecture"]["flow"]["nodes"][-1]["table_name"] = "unplanned_ods"
    elif case == "english_only_architecture_label":
        payload["data_architecture"]["flow"]["nodes"][0]["label"] = "Read Orders"
    elif case == "bad_dependency":
        payload["orchestration_design"]["tasks"][0]["dependencies"] = ["missing"]
    elif case == "task_cycle":
        payload["orchestration_design"]["tasks"][1]["dependencies"] = ["publish"]
    elif case == "scenario":
        payload["testing_and_acceptance"]["scenarios"].pop()
    elif case == "calculation_source":
        payload["processing_design"]["field_calculations"][0]["sources"] = [
            {"table": {"name": "orders", "schema_name": None, "database_name": None}, "field": "missing"},
        ]
    elif case in {"calculation_table", "calculation_field", "calculation_conflict"}:
        calculations = payload["processing_design"]["field_calculations"]
        if case == "calculation_table":
            calculations[0]["target_table"] = "missing_table"
        elif case == "calculation_field":
            calculations[0]["target_field"] = "missing_field"
        else:
            calculations.append({**calculations[0], "calculation": "使用不同的日期口径"})
    elif case == "basis":
        payload["technology_selection"][0]["basis"] = None
    elif case == "fake_result":
        payload["testing_and_acceptance"]["scenarios"][0]["actual_result"] = "passed"
    else:
        payload["physical_data_models"][0]["indexes"].append({
            "name": "ix_missing", "fields": ["missing"], "purpose": "检查索引引用",
        })
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(payload))
    response = client.post(path + "/solution/generate").json()
    assert response["run"]["status"] == "failed" and error in response["run"]["error"]
    assert response["result"] is None


def test_solution_prompt_example_matches_schema():
    SolutionDraft.model_validate(solution_draft_payload())


def test_solution_deduplicates_identical_field_calculations(analysis_project, monkeypatch):
    client, path = analysis_project
    complete_analyses(client, path, monkeypatch)
    payload = solution_draft_payload()
    calculations = payload["processing_design"]["field_calculations"]
    calculations.append(calculations[0].copy())
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(payload))
    view = client.post(path + "/solution/generate").json()
    assert view["run"]["status"] == "succeeded"
    assert view["result"]["processing_design"]["field_calculations"] == calculations[:1]
