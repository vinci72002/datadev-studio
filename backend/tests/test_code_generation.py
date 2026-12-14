import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from app.integrations.llm import deepseek
from app.modules.code_generation.context import build_implementation_context, compact_json
from app.modules.code_generation.schemas import CodeResult
from app.modules.solutions.compatibility import read_saved_result
from app.modules.solutions.schemas import SolutionParameters

from test_requirements import DDL, DOCUMENT, analysis_project
from test_solutions import complete_analyses, completion, solution_draft_payload, solution_payload

MYSQL_JOB = """-- datadev: deploy
DELIMITER $$
CREATE PROCEDURE rollup_daily(IN p_date DATE)
BEGIN
    SELECT SUM(gross) FROM orders;
END$$
DELIMITER ;
-- datadev: run
CALL rollup_daily(${biz_date});
"""


def code_payload():
    return {
        "project_name": "daily_orders",
        "files": [
            {"path": "README.md", "language": "markdown", "description": "执行说明",
             "content": "# 日报\n\n## 设计假设\n\n业务时区待部署时配置。\n"},
            {"path": "02_job.sql", "language": "sql", "description": "订单汇总",
             "content": "-- A01\nSELECT SUM(gross) FROM orders;\n"},
            {"path": "01_ddl.sql", "language": "sql", "description": "定义", "content": "CREATE TABLE daily (id INT);"},
            {"path": "03_dq.sql", "language": "sql", "description": "检查",
             "content": "SELECT 'required_id' AS check_name, 0 AS failed_count;"},
        ],
        "workflow": {"name": "daily", "tasks": [
            {"path": "02_job.sql", "name": "rollup", "depends_on": [], "parameters": []},
            {"path": "03_dq.sql", "name": "check", "depends_on": ["02_job.sql"], "parameters": []},
        ], "global_parameters": [], "cron": None, "timezone": None},
        "implementation_notes": ["按 A01 配置业务时区。"],
        "unresolved_issues": ["业务时区待确认。"],
    }


def test_implementation_context_preserves_technical_details_and_reduces_size():
    saved = solution_payload()
    saved["solution_overview"]["background"] = "订单项目背景"
    saved["physical_data_models"][0]["fields"][0]["nullable"] = None
    saved["physical_data_models"][0]["fields"][0]["description"] = "统计日期。DEFAULT CURRENT_DATE；未知业务日期保留 NULL。"
    saved["physical_data_models"][0]["partition"] = {"fields": ["day"], "strategy": "按月范围分区"}
    saved["physical_data_models"][0]["indexes"] = [{"name": "ix_day", "fields": ["day"], "purpose": "历史回算"}]
    saved["technology_selection"][0]["conditions"] = ["使用既有 PostgreSQL 实例。"]
    parameters = SolutionParameters(constraints="禁止跨库连接。")

    implementation = build_implementation_context(read_saved_result(saved), parameters)

    assert implementation["technology"]["technical_constraints"] == "禁止跨库连接。"
    assert implementation["technology"]["engines"]["compute_engine"] == saved["technology_selection"][0]["technology"]
    assert implementation["technology"]["conditions"][0]["conditions"] == ["使用既有 PostgreSQL 实例。"]
    assert implementation["data_architecture"]["flow"]["nodes"][-1]["technical_name"] == "example_daily"
    assert implementation["physical_data_models"] == saved["physical_data_models"]
    assert implementation["processing_design"] == saved["processing_design"]
    assert implementation["orchestration_design"]["tasks"] == saved["orchestration_design"]["tasks"]
    assert "flow" not in implementation["orchestration_design"]
    assert implementation["data_quality_and_operations"] == saved["data_quality_and_operations"]
    assert implementation["testing_and_acceptance"]["scenarios"][0]["expected_result"]
    assert "actual_result" not in implementation["testing_and_acceptance"]["scenarios"][0]
    assert implementation["deployment_and_rollback"] == saved["deployment_and_rollback"]
    assert implementation["assumptions_and_risks"] == saved["assumptions_and_risks"]
    assert "solution_overview" not in implementation
    before = len(compact_json(saved).encode("utf-8"))
    after = len(compact_json(implementation).encode("utf-8"))
    print(f"Mock solution context: {before} -> {after} UTF-8 bytes ({(before - after) / before:.1%} reduction)")
    assert after < before


@pytest.mark.parametrize("paths", [
    ["../escape.sql"], ["/abs.sql"], ["sql\\escape.sql"], ["C:/drive.sql"],
    ["sql//broken.sql"], ["sql/.git/config"], ["sql/CON.txt"], ["file.sql."],
    ["SQL/File.sql", "sql/file.sql"], ["sql/file.sql", "SQL"],
    ["sql/café.sql", "sql/cafe\u0301.sql"],
])
def test_unsafe_or_conflicting_file_paths_are_rejected(paths):
    payload = code_payload()
    payload["files"] = [
        {"path": path, "language": "sql", "description": "查询", "content": "SELECT 1;\n"} for path in paths
    ]
    with pytest.raises(ValidationError):
        CodeResult.model_validate(payload)


def create_solution(client, path, monkeypatch, payload=None):
    complete_analyses(client, path, monkeypatch)
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(payload or solution_draft_payload()))
    response = client.post(path + "/solution/generate")
    assert response.json()["run"]["status"] == "succeeded"


def test_code_generation_edit_download_and_truncation_preserves_previous_result(analysis_project, monkeypatch):
    client, path = analysis_project
    url = path + "/code"
    assert client.get(url).json()["solution_ready"] is False
    assert client.post(url + "/generate", json={}).status_code == 409
    assert client.get(url + "/download/zip").status_code == 404
    create_solution(client, path, monkeypatch)
    calls = []

    def generate(model, key, system, user, *, schema, function_name):
        assert function_name == "generate_code"
        assert "$ref" in schema["properties"]["files"]
        assert model == "deepseek-flash"
        assert "禁止虚构" in system and "输出 JSON Schema" not in user
        inputs = json.loads(user.split("项目输入 JSON：\n", 1)[1])
        assert set(inputs) == {"document", "database_metadata", "implementation", "confirmed_decisions",
                               "platform_reference", "output_sizing"}
        assert inputs["document"] == DOCUMENT and "ddl" not in inputs["database_metadata"]
        assert inputs["database_metadata"]["tables"]
        assert inputs["confirmed_decisions"] == []
        assert inputs["implementation"]["assumptions_and_risks"][0]["id"] == "A01"
        calls.append(user)
        return deepseek.Completion(json.dumps(code_payload()), 4700, 1500, "stop")

    monkeypatch.setattr(deepseek, "complete_structured", generate)
    created = client.post(url + "/generate", json={}).json()
    assert len(calls) == 1
    assert created["run"]["status"] == "succeeded"
    assert created["run"]["input_tokens"] == 4700 and created["run"]["output_tokens"] == 1500
    assert created["run"]["duration_ms"] >= 0 and created["file_count"] == 4
    assert created["design_assumptions"][0]["id"] == "A01"
    assert created["result"]["files"][0]["content"].count("## 设计假设") == 1
    assert "| check | SQL | 03_dq.sql 运行区 | rollup |" in created["result"]["files"][0]["content"]
    assert client.get(url).json()["result"] == created["result"]

    edit = {"path": "02_job.sql", "content": "-- 工程师修改\nSELECT 1;\n", "expected_revision": created["revision"]}
    response = client.put(url + "/file", json=edit)
    assert response.status_code == 200, response.text
    edited = response.json()
    assert edited["edited"] and edited["revision"] != created["revision"]
    assert client.put(url + "/file", json=edit).status_code == 409
    assert client.post(url + "/generate", json={}).status_code == 409
    assert len(calls) == 1
    file = client.get(url + "/download/file", params={"path": edit["path"]})
    assert file.content.decode() == edit["content"]
    assert "02_job.sql" in file.headers["Content-Disposition"]
    assert client.get(url + "/download/file", params={"path": "../rollup.sql"}).status_code == 404
    zipped = client.get(url + "/download/zip")
    with ZipFile(BytesIO(zipped.content)) as archive:
        assert archive.namelist() == ["README.md", "01_ddl.sql", "02_job.sql", "03_dq.sql"]
        assert archive.read(edit["path"]).decode() == edit["content"]

    attempts = []
    def truncated(*args, **kwargs):
        from sqlalchemy.orm import Session

        from app.main import app
        from app.modules.code_generation.models import ProjectCode
        from uuid import UUID

        with Session(app.state.database) as db:
            current = db.get(ProjectCode, UUID(path.rsplit("/", 1)[-1]))
            assert current.status == "running" and str(current.revision) == edited["revision"]
            assert current.result == edited["result"]
        attempts.append(args)
        return deepseek.Completion('{"files":[', 4700, 8192, "length")

    monkeypatch.setattr(deepseek, "complete_structured", truncated)
    confirmed = {"overwrite_edits": True, "expected_revision": edited["revision"]}
    failed = client.post(url + "/generate", json=confirmed).json()
    assert len(attempts) == 1
    assert failed["run"]["status"] == "failed" and "截断" in failed["run"]["error"]
    assert failed["run"]["output_tokens"] == 8192
    assert failed["result"] == edited["result"] and failed["edited"]
    assert failed["revision"] == edited["revision"]
    assert client.get(url + "/download/zip").status_code == 200

    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: deepseek.Completion('{"files":[', 6001, 6370, "stop"))
    malformed = client.post(url + "/generate", json=confirmed).json()
    assert malformed["run"]["status"] == "failed" and "不是有效的 JSON" in malformed["run"]["error"]
    assert malformed["result"] == edited["result"] and malformed["revision"] == edited["revision"]

    monkeypatch.setattr(deepseek, "complete_structured", generate)
    replaced = client.post(url + "/generate", json=confirmed).json()
    assert replaced["run"]["status"] == "succeeded"
    assert replaced["result"] == created["result"] and not replaced["edited"]
    assert replaced["revision"] != edited["revision"]


def test_code_accepts_json_wrapper_and_literal_whitespace_without_modifying_file(analysis_project, monkeypatch):
    client, path = analysis_project
    create_solution(client, path, monkeypatch)
    payload = code_payload()
    content = 'SELECT "id"\n\tFROM orders;\n-- C:\\sql\n'
    payload["files"][1]["content"] = content
    raw = json.dumps(payload)
    raw = raw.replace(json.dumps(content), json.dumps(content).replace(r"\n", "\n").replace(r"\t", "\t"))
    monkeypatch.setattr(
        deepseek, "complete_structured", lambda *args, **kwargs: deepseek.Completion(f"\ufeff```json\n{raw}\n```", 6001, 6370, "stop"),
    )

    result = client.post(path + "/code/generate", json={}).json()

    assert result["run"]["status"] == "succeeded"
    assert result["result"] is not None, result["candidate_findings"]
    assert result["result"]["files"][2]["content"] == content


def test_code_staleness_is_based_on_substantive_inputs(analysis_project, monkeypatch):
    client, path = analysis_project
    create_solution(client, path, monkeypatch)
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(code_payload()))
    url = path + "/code"
    assert client.post(url + "/generate", json={}).json()["run"]["status"] == "succeeded"
    assert client.put(path + "/delivery", json={
        "requirement_number": "REQ-023", "developer_name": "工程师",
    }).status_code == 200
    assert not client.get(url).json()["stale"]

    same_design = solution_draft_payload()
    same_design["solution_overview"]["background"] = "不同的背景说明"
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(same_design))
    assert client.post(path + "/solution/generate").json()["run"]["status"] == "succeeded"
    assert not client.get(url).json()["stale"]
    same_design["processing_design"]["common_mechanisms"]["write_strategy"] = "按业务日替换结果。"
    assert client.post(path + "/solution/generate").json()["run"]["status"] == "succeeded"
    assert client.get(url).json()["stale"]

    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(code_payload()))
    assert not client.post(url + "/generate", json={}).json()["stale"]
    assert client.put(path + "/sources/document", json={"text": DOCUMENT + "新增计算口径。"}).status_code == 200
    assert client.get(url).json()["stale"]
    assert client.post(url + "/generate", json={}).status_code == 409


def test_code_reports_conflict_without_saving_incomplete_delivery(analysis_project, monkeypatch):
    client, path = analysis_project
    create_solution(client, path, monkeypatch)
    payload = code_payload()
    payload["files"] = []
    payload["unresolved_issues"] = ["技术方案引用的汇率字段缺失。"]
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(payload))
    view = client.post(path + "/code/generate", json={}).json()

    assert view["run"]["status"] == "failed"
    assert "files" in view["run"]["error"]
    assert view["result"] is None


def daily_review_inputs():
    fields = [
        {"name": "stat_date", "data_type": "DATE", "nullable": False},
        {"name": "user_id", "data_type": "BIGINT", "nullable": False},
        {"name": "total_amount", "data_type": "DECIMAL(18,2)", "nullable": True},
    ]
    return {
        "database_metadata": {"dialect": "mysql", "tables": [
            {"name": "transactions", "columns": [{"name": name} for name in ("dt", "status", "user_id", "amount")]},
        ]},
        "implementation": {
            "technology": {"engines": {"target_storage": "MySQL", "scheduler": "DolphinScheduler"}},
            "physical_data_models": [{"name": "daily", "fields": fields}],
            "processing_design": {
                "field_calculations": [], "scenarios": [{"mode": "historical_recompute"}],
                "common_mechanisms": {"write_strategy": "UPSERT 并清理陈旧记录"},
            },
            "data_quality_and_operations": {"alerts": ["DQ 不通过时告警"]},
        },
    }


def test_review_only_checks_job_and_dq():
    from app.modules.code_generation.review import review_delivery

    package = code_payload()
    package["files"][0]["content"] = "TRUNCATE TABLE daily;"
    package["files"][2]["content"] = "invalid DDL"
    package["files"][1]["content"] = (
        "SELECT t.amount FROM transactions t WHERE status='SUCCESS' AND dt='${biz_date}';"
    )
    package["files"][3]["content"] = (
        "SELECT 'coverage' AS check_name, COUNT(*) AS failed_count FROM transactions t WHERE status='FAILED';"
    )
    package["workflow"]["tasks"][0]["parameters"] = [{"name": "biz_date", "type": "DATE", "default": None}]
    findings = review_delivery(CodeResult.model_validate(package), daily_review_inputs())
    assert {(item.path, item.rule, item.blocking) for item in findings} == {
        ("02_job.sql", "海豚参数绑定", True),
        ("03_dq.sql", "Job 与 DQ 口径", False),
    }
    package["files"][1]["content"] = "SELECT t.amount FROM transactions t WHERE status='SUCCESS';"
    findings = review_delivery(CodeResult.model_validate(package), daily_review_inputs())
    assert [(item.path, item.rule, item.blocking) for item in findings] == [
        ("03_dq.sql", "Job 与 DQ 口径", False),
    ]


def test_dq_template_accepts_cte_union_and_warns_about_missing_output_columns():
    from app.modules.code_generation.review import review_delivery

    payload = code_payload()
    payload["files"][1]["content"] = "SELECT 1;"
    payload["files"][3]["content"] = """
WITH scoped AS (SELECT user_id, amount FROM transactions)
SELECT 'user_id' AS check_name, COUNT(*) AS failed_count FROM scoped WHERE user_id IS NULL
UNION ALL SELECT 'amount', COUNT(*) FROM scoped WHERE amount IS NULL
UNION ALL SELECT 'negative_amount', COUNT(*) FROM scoped WHERE amount < 0;
"""
    inputs = daily_review_inputs()
    assert review_delivery(CodeResult.model_validate(payload), inputs) == []
    payload["files"][3]["content"] = "SELECT 1;"
    findings = review_delivery(CodeResult.model_validate(payload), inputs)
    assert [(item.path, item.rule, item.blocking) for item in findings] == [("03_dq.sql", "DQ 输出", False)]


def test_blocked_candidate_preserves_delivery_then_accepts_revalidated_code(analysis_project, monkeypatch):
    client, path = analysis_project
    create_solution(client, path, monkeypatch)
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(code_payload()))
    first = client.post(path + "/code/generate", json={}).json()
    assert first["run"]["status"] == "succeeded"
    faulty = code_payload()
    faulty["files"][1]["content"] = "SELECT\n  FROM orders WHERE;"
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(faulty))
    result = client.post(path + "/code/generate", json={}).json()
    assert result["run"]["status"] == "succeeded" and result["review_status"] == "blocked"
    assert any(item["rule"] == "SQL 语法或执行入口" and item["line"] == 2 for item in result["candidate_findings"])
    assert result["result"] == first["result"] and result["revision"] == first["revision"]
    candidate_revision = result["candidate"]["revision"]
    assert client.get(path + "/code").json()["candidate"]["revision"] == candidate_revision
    preview = client.post(path + "/deployments/preview", json={
        "revision": candidate_revision, "environment": "开发",
        "files": [{"path": "02_job.sql", "connection_id": candidate_revision,
                   "capability": "database_change", "parameters": {}}],
    })
    assert preview.status_code == 409, preview.text
    revised = client.put(path + "/code/file", json={
        "path": "02_job.sql", "content": "SELECT 42;", "expected_revision": candidate_revision,
    }).json()
    assert revised["candidate"] is None and revised["delivery_status"] == "ready"
    assert revised["run"]["status"] == "succeeded" and revised["revision"] != first["revision"]


def test_review_defers_procedure_body_to_target_database():
    from app.modules.code_generation.review import review_delivery

    package = code_payload()
    package["files"][1]["content"] = MYSQL_JOB
    package["workflow"]["tasks"][0]["parameters"] = [{"name": "biz_date", "type": "DATE", "default": None}]
    findings = review_delivery(CodeResult.model_validate(package), daily_review_inputs())
    assert [(item.rule, item.blocking) for item in findings] == [("例程验证", False)]


def test_deployment_safety_is_separate_from_quality_review():
    from app.modules.code_generation.artifacts import check_deployment_sql, database_payload
    from app.modules.code_generation.review import review_delivery

    package = code_payload()
    package["files"][1]["content"] = "DELETE FROM transactions;"
    assert not review_delivery(CodeResult.model_validate(package), daily_review_inputs())
    with pytest.raises(ValueError, match="范围条件"):
        check_deployment_sql("DELETE FROM transactions;", "mysql")
    with pytest.raises(ValueError, match="重新创建业务源表"):
        database_payload("01_ddl.sql", "CREATE TABLE transactions (id INT);", "mysql",
                         fixed=True, source_tables={"transactions"})


def test_provider_uses_strict_code_function_and_preserves_file_content(monkeypatch):
    import httpx

    from app.modules.code_generation.response import parse_code_response
    from app.modules.code_generation.schemas import DELIVERY_FILES, ModelCodeResponse

    payload = code_payload()
    content = 'SELECT "value", \'C:\\\\data\';\n\t-- 中文'
    payload["files"][0]["content"] = content
    payload["files"] = {file["path"]: {"description": file["description"], "content": file["content"]}
                        for file in payload["files"]}

    def handler(request):
        assert str(request.url) == "https://api.deepseek.com/beta/chat/completions"
        body = json.loads(request.content)
        assert body["tool_choice"]["function"]["name"] == "generate_code"
        function = body["tools"][0]["function"]
        assert function["strict"] is True
        file_schema = function["parameters"]["properties"]["files"]
        assert file_schema["additionalProperties"] is False
        assert set(file_schema["required"]) == set(DELIVERY_FILES)
        assert set(file_schema["properties"]["02_job.sql"]["required"]) == {"description", "content"}
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "tool_calls",
            "message": {"tool_calls": [{"type": "function", "function": {
                "name": "generate_code", "arguments": json.dumps(payload),
            }}]},
        }]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs:
                        real_client(transport=httpx.MockTransport(handler), **kwargs))
    response = deepseek.complete_structured(
        "deepseek-flash", "fixture-key", "system", "user",
        schema=ModelCodeResponse.model_json_schema(), function_name="generate_code",
    )
    assert response.finish_reason == "stop"
    result = parse_code_response(response.text)
    assert [file.path for file in result.files] == list(DELIVERY_FILES)
    assert result.files[0].content == content
    payload["files"]["extra.sql"] = {"description": "额外文件", "content": "SELECT 1;"}
    with pytest.raises(ValidationError):
        parse_code_response(json.dumps(payload))


def test_duplicates_and_human_confirmations(analysis_project, monkeypatch):
    client, path = analysis_project
    create_solution(client, path, monkeypatch)
    url = path + "/code"
    decision = "经需求方确认，订单金额使用源表未舍入值。"
    payload = code_payload()

    def model(_model, _key, _system, user, **kwargs):
        inputs = json.loads(user.split("项目输入 JSON：\n", 1)[1])
        assert inputs["confirmed_decisions"] == [decision]
        return completion(payload)

    monkeypatch.setattr(deepseek, "complete_structured", model)
    created = client.post(url + "/generate", json={"confirmed_decisions": [decision]}).json()
    assert created["confirmed_decisions"] == [decision]
    assert created["generation_metadata"]["prompt_version"]
    assert created["result"]["files"][0]["path"] == "README.md"
    duplicate = json.dumps(code_payload()).replace('"language":', '"language":"shell","language":', 1)
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs:
                        deepseek.Completion(duplicate, 10, 20, "stop"))
    failed = client.post(url + "/generate", json={}).json()
    assert "重复" in failed["run"]["error"]
    assert failed["revision"] == created["revision"] and failed["candidate"] is None
    payload["files"][-1]["path"] = "extra/03_dq.sql"
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(payload))
    rejected = client.post(url + "/generate", json={}).json()
    assert rejected["run"]["status"] == "failed" and rejected["revision"] == created["revision"]


def test_review_distinguishes_cte_aliases_from_physical_fields():
    from app.modules.code_generation.review import review_delivery

    package = code_payload()
    package["files"][1]["content"] = (
        "WITH incoming AS (SELECT t.amount AS qty FROM transactions t) SELECT t.qty FROM incoming t;"
    )
    assert review_delivery(CodeResult.model_validate(package), daily_review_inputs()) == []
    package["files"][1]["content"] = "SELECT t.missing FROM transactions t;"
    findings = review_delivery(CodeResult.model_validate(package), daily_review_inputs())
    assert [(item.rule, item.line, item.blocking) for item in findings] == [("字段名", 1, True)]


def test_inventory_fixed_delivery_keeps_assumptions_and_uses_one_runtime_statement():
    from app.modules.code_generation.artifacts import runtime_type, sync_readme
    from app.modules.code_generation.schemas import GeneratedCodeResult

    payload = code_payload()
    payload["project_name"] = "warehouse_inventory"
    payload["files"][0]["content"] = "# 库存\n\n## 设计假设\n\n未指定冻结库存口径，暂按可售数量。"
    payload["files"][1]["content"] = "INSERT INTO inventory_total SELECT warehouse, SUM(qty) FROM inventory GROUP BY warehouse;"
    payload["files"][2]["content"] = "CREATE TABLE inventory_total (warehouse INT PRIMARY KEY, qty BIGINT);"
    payload["files"][3]["content"] = "SELECT warehouse FROM inventory_total WHERE qty < 0;"
    result = GeneratedCodeResult.model_validate(payload)
    sync_readme(result)
    assert "暂按可售数量" in result.files[0].content
    assert len(result.files) == 4
    assert runtime_type(result.files[2].content, "mysql") == 1
    assert runtime_type(result.files[3].content, "mysql") == 0
    with pytest.raises(ValueError):
        runtime_type("SELECT 1; CREATE TABLE x(id INT);", "mysql")
