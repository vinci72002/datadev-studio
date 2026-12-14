import json

import pytest

from app.integrations.llm import deepseek
from app.modules.requirements.context import PROMPTS
from app.modules.requirements.stage_3_schema import Stage3Result

from test_requirements import DDL, DOCUMENT, analysis_project
from test_stage_2_requirements import complete_stage_1, completion, stage_2_payload


def stage_3_payload():
    evidence = [{"source": "document", "excerpt": "汇总每日订单金额"}]
    return {
        "data_processing": [
            {"topic": "time_window", "item": "统计窗口", "requirement": "汇总每日订单金额。",
             "basis": "explicit", "evidence": evidence},
            {"topic": "schedule", "item": "调度口径", "requirement": "待确认统计时区及日切边界。",
             "basis": "pending", "evidence": []},
        ],
        "quality_and_acceptance": [
            {"name": "业务键唯一", "check_type": "uniqueness", "check_object": "orders_daily.stat_date",
             "rule": "检查业务日期是否重复", "expected_result": "每个业务日期最多一条",
             "basis": "suggestion", "evidence": []},
        ],
        "non_functional_requirements": [
            {"category": category, "requirement": None, "basis": "unspecified", "evidence": []}
            for category in (
                "performance", "freshness", "volume_scalability", "reliability",
                "security", "retention", "monitoring", "cost",
            )
        ],
    }


def complete_stage_2(client, path, monkeypatch):
    monkeypatch.setattr(deepseek, "complete", lambda *args: completion(stage_2_payload()))
    assert client.post(path + "/requirements/stage-2").json()["run"]["status"] == "succeeded"


def test_stage_3_requires_current_prerequisites_and_saves_results(analysis_project, monkeypatch):
    client, path = analysis_project
    url = path + "/requirements/stage-3"
    empty = client.get(url).json()
    assert not empty["stage_1_ready"] and not empty["stage_2_ready"]
    assert client.post(url).status_code == 409
    complete_stage_1(client, path, monkeypatch)
    assert client.get(url).json()["stage_1_ready"]
    assert client.post(url).status_code == 409
    complete_stage_2(client, path, monkeypatch)

    def mock(model, key, system, user):
        inputs = json.loads(user.split("项目输入 JSON：\n", 1)[1])
        assert set(inputs) == {"document", "ddl", "dialect", "tables", "stage_2_reference"}
        assert inputs["document"] == DOCUMENT and inputs["ddl"] == DDL
        assert "是否排除取消订单" not in user
        reference = inputs["stage_2_reference"]
        assert set(reference) == {"target_data_models", "mapping_and_calculation"}
        targets = reference["target_data_models"]
        assert [table["name"] for table in targets] == ["orders_daily", "order_publish"]
        target = targets[0]
        assert set(target) == {"name", "grain", "unique_key", "specified", "fields"}
        assert target["grain"] == "每日" and target["unique_key"] == ["stat_date"]
        assert target["specified"] == []  # Removed purpose provenance along with the purpose.
        assert target["fields"][0] == {
            "name": "stat_date", "data_type": "DATE", "nullable": False, "meaning": "统计日期", "specified": [],
        }
        mappings = reference["mapping_and_calculation"]["tables"][0]
        assert mappings["table_rules"] == [{"kind": "grouping", "logic": "按业务日期分组"}]
        assert mappings["field_mappings"][0]["open_question"] == "统计时区及日期来源待确认。"
        assert mappings["field_mappings"][1]["source_fields"][0]["field"] == "gross"
        assert mappings["field_mappings"][2]["target_dependencies"] == ["total"]
        assert '"evidence"' not in json.dumps(reference)
        assert "JSON Schema" in user and "quality_and_acceptance" in user
        return completion(stage_3_payload())

    monkeypatch.setattr(deepseek, "complete", mock)
    success = client.post(url).json()
    assert success["run"]["status"] == "succeeded"
    assert success["run"]["input_tokens"] == 800 and success["run"]["output_tokens"] == 450
    assert success["stage_1_ready"] and success["stage_2_ready"]
    assert success["result"] == stage_3_payload()
    assert client.get(url).json() == success

    complete_stage_2(client, path, monkeypatch)
    changed = client.get(url).json()
    assert changed["stage_2_ready"] and changed["stale"]
    complete_stage_1(client, path, monkeypatch)
    changed = client.get(url).json()
    assert changed["stage_1_ready"] and not changed["stage_2_ready"] and changed["stale"]
    assert client.post(url).status_code == 409
    assert client.put(path + "/sources/document", json={"text": DOCUMENT + "变更"}).status_code == 200
    assert not client.get(url).json()["stage_1_ready"]


@pytest.mark.parametrize(("kind", "message"), [
    ("duplicate", "合并"),
    ("missing_category", "全部规定分类"),
    ("unspecified_metric", "必须使用空值"),
    ("missing_proof", "原文依据"),
    ("fabricated_proof", "无法在已保存资料中核验"),
])
def test_stage_3_validates_unified_checklist_and_evidence(analysis_project, monkeypatch, kind, message):
    client, path = analysis_project
    complete_stage_1(client, path, monkeypatch)
    complete_stage_2(client, path, monkeypatch)
    payload = stage_3_payload()
    checks = payload["quality_and_acceptance"]
    nonfunctional = payload["non_functional_requirements"]
    if kind == "duplicate":
        checks.append({**checks[0], "name": "重复验收"})
    elif kind == "missing_category":
        nonfunctional[-1] = nonfunctional[0]
    elif kind == "unspecified_metric":
        nonfunctional[0]["requirement"] = "3 秒内完成"
    elif kind == "missing_proof":
        payload["data_processing"][0]["evidence"] = []
    else:
        payload["data_processing"][0]["evidence"][0]["excerpt"] = "每日 02:00"
    monkeypatch.setattr(deepseek, "complete", lambda *args: completion(payload))

    result = client.post(path + "/requirements/stage-3").json()

    assert result["run"]["status"] == "failed" and result["result"] is None
    assert message in result["run"]["error"]


@pytest.mark.parametrize("upstream", [1, 2])
def test_stage_3_rejects_replaced_upstream_during_run(analysis_project, monkeypatch, upstream):
    client, path = analysis_project
    complete_stage_1(client, path, monkeypatch)
    complete_stage_2(client, path, monkeypatch)

    def mock(*args):
        assert client.post(path + "/requirements/stage-3").status_code == 409
        if upstream == 1:
            complete_stage_1(client, path, monkeypatch)
        else:
            complete_stage_2(client, path, monkeypatch)
        return completion(stage_3_payload())

    monkeypatch.setattr(deepseek, "complete", mock)
    result = client.post(path + "/requirements/stage-3").json()
    assert result["run"]["status"] == "failed"
    assert "Stage 1 或 Stage 2 结果已更新" in result["run"]["error"]
    assert result["result"] is None


def test_stage_3_prompt_example_matches_schema():
    prompt = (PROMPTS / "stage_3_processing.md").read_text(encoding="utf-8")
    Stage3Result.model_validate_json(prompt.split("```json", 1)[1].split("```", 1)[0])
