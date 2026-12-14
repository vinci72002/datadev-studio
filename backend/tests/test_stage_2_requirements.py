import json

import pytest

from app.integrations.llm import deepseek
from app.modules.requirements.context import PROMPTS
from app.modules.requirements.stage_2_schema import Stage2Result

from test_requirements import DDL, DOCUMENT, analysis_project, result_payload


def stage_2_payload():
    source_table = {"name": "orders", "schema_name": None, "database_name": None}
    return {
        "target_data_models": [
            {
                "name": "orders_daily", "purpose": "汇总每日订单金额", "grain": "每日",
                "unique_key": ["stat_date"], "specified": ["purpose"],
                "evidence": [{"source": "document", "excerpt": "汇总每日订单金额"}],
                "fields": [
                    {"name": "stat_date", "data_type": "DATE", "nullable": False, "meaning": "统计日期",
                     "specified": [], "evidence": []},
                    {"name": "total", "data_type": "NUMERIC(12,2)", "nullable": None, "meaning": "订单总额",
                     "specified": [], "evidence": []},
                    {"name": "total_copy", "data_type": None, "nullable": None, "meaning": None,
                     "specified": [], "evidence": []},
                ],
            },
            {
                "name": "order_publish", "purpose": None, "grain": None, "unique_key": None,
                "specified": [], "evidence": [],
                "fields": [{"name": "updated_at", "data_type": "TIMESTAMP", "nullable": False,
                            "meaning": "生成时间", "specified": [], "evidence": []}],
            },
        ],
        "mapping_and_calculation": {
            "tables": [
                {
                    "target_table": "orders_daily",
                    "table_rules": [{"kind": "grouping", "logic": "按业务日期分组", "evidence": []}],
                    "field_mappings": [
                        {"target_field": "stat_date", "source_fields": [], "target_dependencies": [],
                         "mapping_type": None, "calculation": None, "open_question": "统计时区及日期来源待确认。",
                         "evidence": []},
                        {"target_field": "total", "source_fields": [{"table": source_table, "field": "gross"}],
                         "target_dependencies": [], "mapping_type": "AGGREGATE", "calculation": "汇总订单金额",
                         "open_question": None, "evidence": []},
                        {"target_field": "total_copy", "source_fields": [], "target_dependencies": ["total"],
                         "mapping_type": "DERIVED", "calculation": "取目标汇总金额",
                         "open_question": None, "evidence": []},
                    ],
                    "open_questions": [],
                },
                {
                    "target_table": "order_publish", "table_rules": [],
                    "field_mappings": [{"target_field": "updated_at", "source_fields": [], "target_dependencies": [],
                                        "mapping_type": "SYSTEM", "calculation": None,
                                        "open_question": "生成时间口径待确认。", "evidence": []}],
                    "open_questions": [],
                },
            ],
            "open_questions": [],
        },
    }


def completion(payload):
    return deepseek.Completion(json.dumps(payload), 800, 450, "stop")


def complete_stage_1(client, path, monkeypatch):
    monkeypatch.setattr(deepseek, "complete", lambda *args: completion(result_payload()))
    result = client.post(path + "/requirements/stage-1").json()
    assert result["run"]["status"] == "succeeded"


def test_stage_2_requires_valid_stage_1_and_stores_multiple_targets(analysis_project, monkeypatch):
    client, path = analysis_project
    stage2 = path + "/requirements/stage-2"
    assert client.get(stage2).json()["stage_1_ready"] is False
    assert client.post(stage2).status_code == 409

    complete_stage_1(client, path, monkeypatch)
    assert client.get(stage2).json()["stage_1_ready"] is True

    def mock(model, key, system, user):
        inputs = json.loads(user.split("项目输入 JSON：\n", 1)[1])
        assert set(inputs) == {"document", "ddl", "dialect", "tables"}
        assert inputs["document"] == DOCUMENT and inputs["ddl"] == DDL
        assert "是否排除取消订单" not in user
        assert "JSON Schema" in user and '"target_data_models"' in user
        return completion(stage_2_payload())

    monkeypatch.setattr(deepseek, "complete", mock)
    view = client.post(stage2).json()
    assert view["run"]["status"] == "succeeded"
    assert view["run"]["input_tokens"] == 800 and view["run"]["output_tokens"] == 450
    assert view["result"] == stage_2_payload()
    assert client.get(stage2).json() == view

    complete_stage_1(client, path, monkeypatch)
    view = client.get(stage2).json()
    assert view["stage_1_ready"] and view["stale"]
    assert client.put(path + "/sources/document", json={"text": DOCUMENT + "改动"}).status_code == 200
    view = client.get(stage2).json()
    assert not view["stage_1_ready"] and view["stale"]
    assert client.post(stage2).status_code == 409


@pytest.mark.parametrize(("invalid", "error"), [
    ("missing", "有且仅有一条"),
    ("duplicate", "有且仅有一条"),
    ("unknown_source", "不存在的源字段"),
    ("unknown_table", "不存在的源表"),
    ("bad_unique_key", "业务唯一键"),
    ("unresolved", "待确认说明"),
    ("missing_mapping_table", "对应一组字段映射"),
])
def test_stage_2_validates_mapping_integrity(analysis_project, monkeypatch, invalid, error):
    client, path = analysis_project
    complete_stage_1(client, path, monkeypatch)
    payload = stage_2_payload()
    mappings = payload["mapping_and_calculation"]["tables"][0]["field_mappings"]
    if invalid == "missing":
        mappings.pop()
    elif invalid == "duplicate":
        mappings.append(mappings[0])
    elif invalid == "unknown_source":
        mappings[1]["source_fields"][0]["field"] = "unknown"
    elif invalid == "unknown_table":
        mappings[1]["source_fields"][0]["table"]["schema_name"] = "invented"
    elif invalid == "bad_unique_key":
        payload["target_data_models"][0]["unique_key"] = ["not_a_field"]
    elif invalid == "unresolved":
        mappings[0]["open_question"] = None
    else:
        payload["mapping_and_calculation"]["tables"].pop()

    monkeypatch.setattr(deepseek, "complete", lambda *args: completion(payload))
    view = client.post(path + "/requirements/stage-2").json()
    assert view["result"] is None and view["run"]["status"] == "failed"
    assert error in view["run"]["error"]


def test_stage_2_keeps_only_verified_evidence(analysis_project, monkeypatch):
    client, path = analysis_project
    assert client.put(path + "/sources/document", json={"text": DOCUMENT + "\n订单  汇总"}).status_code == 200
    complete_stage_1(client, path, monkeypatch)
    payload = stage_2_payload()
    table = payload["target_data_models"][0]
    table["evidence"] = [{"source": "document", "excerpt": "订单 汇总"}]
    field = table["fields"][0]
    field["specified"] = ["meaning"]
    field["evidence"] = [{"source": "document", "excerpt": "资料中不存在的引文"}]
    monkeypatch.setattr(deepseek, "complete", lambda *args: completion(payload))

    view = client.post(path + "/requirements/stage-2").json()
    assert view["run"]["status"] == "succeeded"
    saved = view["result"]["target_data_models"][0]
    assert saved["evidence"][0]["excerpt"] == "订单  汇总"
    assert saved["fields"][0]["evidence"] == []
    assert saved["fields"][0]["specified"] == []


def test_stage_2_discards_result_if_stage_1_is_replaced_mid_run(analysis_project, monkeypatch):
    client, path = analysis_project
    complete_stage_1(client, path, monkeypatch)

    def mock(*args):
        assert client.post(path + "/requirements/stage-2").status_code == 409
        complete_stage_1(client, path, monkeypatch)
        return completion(stage_2_payload())

    monkeypatch.setattr(deepseek, "complete", mock)
    result = client.post(path + "/requirements/stage-2").json()
    assert result["run"]["status"] == "failed"
    assert "Stage 1 结果已更新" in result["run"]["error"]
    assert result["result"] is None


def test_stage_2_prompt_example_matches_schema():
    prompt = (PROMPTS / "stage_2_modeling.md").read_text(encoding="utf-8")
    Stage2Result.model_validate_json(prompt.split("```json", 1)[1].split("```", 1)[0])
