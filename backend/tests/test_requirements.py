import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.integrations.llm import deepseek
from app.main import app
from app.modules.requirements.models import Stage1Analysis

DOCUMENT = "业务目标是汇总每日订单金额。"
DDL = (
    "CREATE TABLE orders (id INT PRIMARY KEY, gross NUMERIC(12,2)); "
    "CREATE TABLE transactions (id INT PRIMARY KEY, order_id INT);"
)


def result_payload():
    evidence = {"source": "document", "excerpt": "汇总每日订单金额"}
    ddl_evidence = {"source": "ddl", "excerpt": "CREATE TABLE orders"}
    orders = {"name": "orders", "schema_name": None, "database_name": None}
    transactions = {"name": "transactions", "schema_name": None, "database_name": None}
    return {
        "business_overview": {
            "background": "订单统计", "objectives": ["每日汇总订单金额"], "in_scope": [],
            "out_of_scope": [], "grain": "每日", "evidence": [evidence], "assumptions": [],
            "open_questions": ["是否排除取消订单？"],
        },
        "data_sources": {
            "tables": [{
                "table": orders, "purpose": "源订单", "fields": ["id", "gross"],
                "primary_key": ["id"], "evidence": [ddl_evidence],
            }],
            "relationships": [{
                "left_table": orders, "right_table": transactions,
                "column_pairs": [{"left_field": "id", "right_field": "order_id"}],
                "cardinality": None, "basis": "inference", "explanation": "依据字段命名推断。",
                "evidence": [{"source": "ddl", "excerpt": "order_id INT"}],
            }],
            "dependencies": [], "assumptions": [], "open_questions": [],
        },
    }


@pytest.fixture
def analysis_project(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Stage1Analysis.metadata.create_all(engine)
    monkeypatch.setenv("DB_PASSWORD", "test-password")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "never-sent-test-key")
    monkeypatch.setenv("DEEPSEEK_MODEL", "mock-model")
    monkeypatch.setattr("app.main.create_database_engine", lambda settings: engine)
    def forbid_network(*args):
        pytest.fail("Tests must replace the DeepSeek provider")
    monkeypatch.setattr(deepseek, "complete", forbid_network)
    with TestClient(app) as client:
        project = client.post("/api/projects", json={"name": "分析项目"}).json()
        path = f"/api/projects/{project['id']}"
        assert client.put(path + "/sources/document", json={"text": DOCUMENT}).status_code == 200
        assert client.put(path + "/sources/metadata", json={"text": DDL}).status_code == 200
        yield client, path


def test_run_stores_valid_result_and_clears_it_before_reanalysis(analysis_project, monkeypatch):
    client, path = analysis_project
    url = path + "/requirements/stage-1"
    assert client.get(url).json()["result"] is None
    expected_document = DOCUMENT

    def mock(model, api_key, system, user):
        assert model == "mock-model"
        assert api_key == "never-sent-test-key"
        assert "禁止虚构" in system
        assert "Stage 1" in user and "JSON Schema" in user
        inputs = json.loads(user.split("项目输入 JSON：\n", 1)[1])
        assert set(inputs) == {"document", "ddl", "dialect", "tables"}
        assert inputs["document"] == expected_document and inputs["ddl"] == DDL
        assert "primary_key" in user
        return deepseek.Completion(json.dumps(result_payload()), 500, 100, "stop")

    monkeypatch.setattr(deepseek, "complete", mock)
    response = client.post(url)
    assert response.status_code == 200
    result = response.json()
    assert result["run"]["status"] == "succeeded"
    assert result["run"]["input_tokens"] == 500
    assert result["run"]["output_tokens"] == 100
    assert result["run"]["duration_ms"] >= 0
    assert result["result_model"] == "mock-model"
    assert result["result"] == result_payload()
    assert result["stale"] is False
    assert client.get(url).json() == result

    def invalid(*args):
        running = client.get(url).json()
        assert running["run"]["status"] == "running"
        assert running["result"] is None and running["result_at"] is None
        assert running["result_model"] is None and running["stale"] is False
        return deepseek.Completion('{"missing_modules":[]}', 510, 20, "stop")

    monkeypatch.setattr(deepseek, "complete", invalid)
    failed = client.post(url).json()
    assert failed["run"]["status"] == "failed" and failed["run"]["output_tokens"] == 20
    assert "缺少必填字段 business_overview" in failed["run"]["error"]
    assert failed["result"] is None
    assert failed["result_at"] is None
    assert failed["stale"] is False
    assert client.get(url).json() == failed

    monkeypatch.setattr(deepseek, "complete", mock)
    replaced = client.post(url).json()
    assert replaced["run"]["status"] == "succeeded" and not replaced["stale"]
    assert replaced["result_at"] != result["result_at"]

    expected_document = DOCUMENT + "新增说明。"
    assert client.put(path + "/sources/document", json={"text": expected_document}).status_code == 200
    assert client.get(url).json()["stale"] is True
    assert client.post(url).json()["stale"] is False
    assert client.put(path + "/sources/metadata", json={"text": DDL + " -- 新说明"}).status_code == 200
    assert client.get(url).json()["stale"] is True


@pytest.mark.parametrize("invalid", ["table", "qualifier", "field", "primary_key", "join", "evidence"])
def test_source_validation_rejects_unsupported_claims(analysis_project, monkeypatch, invalid):
    client, path = analysis_project
    result = result_payload()
    table = result["data_sources"]["tables"][0]
    if invalid == "table":
        table["table"]["name"] = "不存在的表"
    elif invalid == "qualifier":
        table["table"]["schema_name"] = "public"
    elif invalid == "field":
        table["fields"].append("fake_field")
    elif invalid == "primary_key":
        table["primary_key"] = ["gross"]
    elif invalid == "join":
        result["data_sources"]["relationships"][0]["column_pairs"][0]["right_field"] = "fake_field"
    else:
        result["business_overview"]["evidence"][0]["excerpt"] = "不存在的证据"
    monkeypatch.setattr(deepseek, "complete", lambda *args: deepseek.Completion(json.dumps(result), 82, 19, "stop"))
    view = client.post(path + "/requirements/stage-1").json()
    assert view["result"] is None and view["run"]["status"] == "failed"
    assert view["run"]["error"]


@pytest.mark.parametrize("kind", ["complete_table", "full_ddl", "verbose_document"])
def test_rejects_full_ddl_and_long_evidence(analysis_project, monkeypatch, kind):
    client, path = analysis_project
    payload = result_payload()
    if kind == "verbose_document":
        excerpt = DOCUMENT * 10
        assert client.put(path + "/sources/document", json={"text": excerpt}).status_code == 200
        payload["business_overview"]["evidence"] = [{"source": "document", "excerpt": excerpt}]
    else:
        excerpt = DDL if kind == "full_ddl" else DDL.split(";", 1)[0] + ";"
        payload["data_sources"]["tables"][0]["evidence"] = [{"source": "ddl", "excerpt": excerpt}]

    monkeypatch.setattr(deepseek, "complete", lambda *args: deepseek.Completion(json.dumps(payload), 80, 30, "stop"))
    result = client.post(path + "/requirements/stage-1").json()
    assert result["run"]["status"] == "failed"
    assert "必要的短片段" in result["run"]["error"]


@pytest.mark.parametrize(("reason", "content", "message"), [
    ("length", None, "达到输出 Token 上限"),
    ("content_filter", None, "内容过滤"),
    ("stop", "  ", "空的分析结果"),
    ("unexpected", "{}", "未正常完成"),
])
def test_finish_reason_identifies_failure_without_saving(analysis_project, monkeypatch, reason, content, message):
    client, path = analysis_project
    monkeypatch.setattr(deepseek, "complete", lambda *args: deepseek.Completion(content, 3502, 8192, reason))

    result = client.post(path + "/requirements/stage-1").json()

    assert result["run"]["status"] == "failed"
    assert result["run"]["output_tokens"] == 8192
    assert message in result["run"]["error"]
    assert result["result"] is None


def test_source_update_during_analysis_prevents_stale_write(analysis_project, monkeypatch):
    client, path = analysis_project
    url = path + "/requirements/stage-1"
    def mock(*args):
        assert client.get(url).json()["run"]["status"] == "running"
        assert client.post(url).status_code == 409
        assert client.put(path + "/sources/document", json={"text": "本次分析期间更新的内容。"}).status_code == 200
        return deepseek.Completion(json.dumps(result_payload()), 19, 23, "stop")

    monkeypatch.setattr(deepseek, "complete", mock)
    view = client.post(url).json()
    assert view["run"]["status"] == "failed" and view["result"] is None
    assert "已更新" in view["run"]["error"]


def test_prerequisites_and_missing_key_do_not_invoke_provider(analysis_project, monkeypatch):
    client, path = analysis_project
    project = client.post("/api/projects", json={"name": "缺少资料"}).json()
    other = f"/api/projects/{project['id']}/requirements/stage-1"
    assert client.post(other).status_code == 422
    assert client.get(other).json()["run"] is None
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    assert client.get(path + "/requirements/stage-1").json()["configured"] is False
    assert client.post(path + "/requirements/stage-1").status_code == 503


def test_deepseek_uses_json_mode_and_reads_mock_http_usage(monkeypatch, caplog):
    caplog.set_level("INFO", logger=deepseek.logger.name)
    async_client = httpx.AsyncClient
    def provider(request):
        assert str(request.url) == deepseek.DEEPSEEK_URL
        assert request.headers["Authorization"] == "Bearer fake-key"
        body = json.loads(request.content)
        assert body["model"] == "mock-model"
        assert body["response_format"] == {"type": "json_object"}
        assert body["thinking"] == {"type": "disabled"}
        assert "reasoning_effort" not in body
        assert body["messages"][0] == {"role": "system", "content": "system"}
        return httpx.Response(200, json={
            "id": "mock-response-id",
            "model": "mock-model",
            "choices": [{"message": {"content": "{}", "reasoning_content": "private reasoning"}, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30,
                "prompt_cache_hit_tokens": 4, "prompt_cache_miss_tokens": 6,
                "completion_tokens_details": {"reasoning_tokens": 12},
            },
        })
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: async_client(
        transport=httpx.MockTransport(provider), **kwargs,
    ))
    assert deepseek.complete("mock-model", "fake-key", "system", "user") == deepseek.Completion("{}", 10, 20, "stop")
    record = json.loads(caplog.records[-1].getMessage().removeprefix("deepseek_usage "))
    assert record["attempts"] == 1
    assert record["response_id"] == "mock-response-id"
    assert record["usage"]["completion_tokens_details"]["reasoning_tokens"] == 12
    assert record["usage"]["total_tokens"] == 30
    assert "private reasoning" not in caplog.text and "fake-key" not in caplog.text


def test_deepseek_http_error_is_not_retried(monkeypatch):
    requests = []
    async_client = httpx.AsyncClient

    def provider(request):
        requests.append(request)
        return httpx.Response(429)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: async_client(
        transport=httpx.MockTransport(provider), **kwargs,
    ))
    with pytest.raises(deepseek.ProviderError, match="429"):
        deepseek.complete("mock-model", "fake-key", "system", "user")
    assert len(requests) == 1



def test_stage_1_prompt_example_matches_result_schema():
    from app.modules.requirements.context import PROMPTS
    from app.modules.requirements.schemas import Stage1Result

    prompt = (PROMPTS / "stage_1_foundation.md").read_text(encoding="utf-8")
    example = prompt.split("```json", 1)[1].split("```", 1)[0]
    Stage1Result.model_validate_json(example)


def test_schema_validation_logs_details_without_response_text(analysis_project, monkeypatch, caplog):
    client, path = analysis_project
    result = result_payload()
    result["data_sources"]["tables"][0]["table"] = "private content"
    monkeypatch.setattr(deepseek, "complete", lambda *args: deepseek.Completion(json.dumps(result), 82, 19, "stop"))

    view = client.post(path + "/requirements/stage-1").json()

    assert "data_sources.tables.0.table" in view["run"]["error"]
    assert "llm_schema_validation_failed" in caplog.text
    assert "data_sources.tables.0.table" in caplog.text
    assert "private content" not in caplog.text
