import json

import pytest

from app.integrations.llm import deepseek
from app.modules.requirements.context import PROMPTS
from app.modules.requirements.stage_4_schema import Stage4Result

from test_requirements import DDL, DOCUMENT, analysis_project
from test_stage_2_requirements import complete_stage_1, completion
from test_stage_3_requirements import complete_stage_2, stage_3_payload


def complete_stage_3(client, path, monkeypatch):
    monkeypatch.setattr(deepseek, "complete", lambda *args: completion(stage_3_payload()))
    assert client.post(path + "/requirements/stage-3").json()["run"]["status"] == "succeeded"


def stage_4_payload():
    return {
        "risks_and_open_questions": [
            {
                "title": "统计时区待确认",
                "type": "REQUIREMENT_GAP",
                "severity": "HIGH",
                "affected_objects": ["订单日报", "交易日期"],
                "description": "需求指定每日汇总，统计时区未提供。",
                "impact": "跨日订单可能归入错误日期。",
                "recommendation": "请业务方确认统计时区及日切边界。",
                "blocks_design": True,
                "evidence": [{"source": "document", "excerpt": "汇总每日订单金额"}],
            }
        ],
    }


def test_stage_4_requires_order_but_sends_only_original_sources(analysis_project, monkeypatch):
    client, path = analysis_project
    url = path + "/requirements/stage-4"
    assert client.post(url).status_code == 409
    complete_stage_1(client, path, monkeypatch)
    assert client.post(url).status_code == 409
    complete_stage_2(client, path, monkeypatch)
    assert client.post(url).status_code == 409
    complete_stage_3(client, path, monkeypatch)
    assert client.get(url).json()["stage_3_ready"]

    def mock(model, key, system, user):
        instruction, raw_inputs = user.split("项目输入 JSON：\n", 1)
        inputs = json.loads(raw_inputs)
        assert set(inputs) == {"document", "ddl", "dialect", "tables"}
        assert inputs["document"] == DOCUMENT and inputs["ddl"] == DDL
        assert inputs["tables"][0]["name"] == "orders"
        assert "JSON Schema" in instruction and "Stage4Result" in instruction
        assert all(f'"stage_{number}_result"' not in user for number in range(1, 4))
        return completion(stage_4_payload())

    monkeypatch.setattr(deepseek, "complete", mock)
    saved = client.post(url).json()
    assert saved["result"] == stage_4_payload() and not saved["stale"]
    assert saved["run"]["status"] == "succeeded" and saved["run"]["output_tokens"] == 450
    assert client.get(url).json() == saved

    complete_stage_1(client, path, monkeypatch)
    view = client.get(url).json()
    assert not view["stale"] and not view["stage_3_ready"]
    assert view["result"] == saved["result"]
    assert client.post(url).status_code == 409
    assert client.put(path + "/sources/document", json={"text": DOCUMENT + "补充"}).status_code == 200
    assert client.get(url).json()["stale"]


def test_stage_4_accepts_and_persists_empty_list(analysis_project, monkeypatch):
    client, path = analysis_project
    complete_stage_1(client, path, monkeypatch)
    complete_stage_2(client, path, monkeypatch)
    complete_stage_3(client, path, monkeypatch)
    empty = {"risks_and_open_questions": []}
    monkeypatch.setattr(deepseek, "complete", lambda *args: completion(empty))
    url = path + "/requirements/stage-4"
    view = client.post(url).json()
    assert view["run"]["status"] == "succeeded" and view["result"] == empty
    assert client.get(url).json() == view


@pytest.mark.parametrize("invalid", ["unverified_evidence", "severity", "source_changed"])
def test_stage_4_rejects_invalid_or_outdated_result(analysis_project, monkeypatch, invalid):
    client, path = analysis_project
    complete_stage_1(client, path, monkeypatch)
    complete_stage_2(client, path, monkeypatch)
    complete_stage_3(client, path, monkeypatch)
    payload = stage_4_payload()

    def mock(*args):
        if invalid == "unverified_evidence":
            payload["risks_and_open_questions"][0]["evidence"][0]["excerpt"] = "不存在的证据"
        elif invalid == "severity":
            payload["risks_and_open_questions"][0]["severity"] = "UNKNOWN"
        else:
            assert client.put(path + "/sources/document", json={"text": DOCUMENT + "新版本"}).status_code == 200
        return completion(payload)

    monkeypatch.setattr(deepseek, "complete", mock)
    view = client.post(path + "/requirements/stage-4").json()
    assert view["run"]["status"] == "failed" and view["result"] is None
    expected = {"severity": "severity", "unverified_evidence": "无法在已保存资料中核验", "source_changed": "已更新"}
    assert expected[invalid] in view["run"]["error"]


def test_stage_4_prompt_example_matches_schema():
    text = (PROMPTS / "stage_4_review.md").read_text(encoding="utf-8")
    Stage4Result.model_validate_json(text.split("```json", 1)[1].split("```", 1)[0])
