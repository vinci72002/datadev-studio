from io import BytesIO
from urllib.parse import unquote

from docx import Document
from PIL import Image
from pypdf import PdfReader
import pytest

from app.integrations.llm import deepseek
from app.modules.solutions.compatibility import read_saved_result
from app.modules.solutions.schemas import FlowGraph, FlowNode
from app.services.solution_export.document import Section, SolutionDocument, Table
from app.services.solution_export.graphs import graph_png
from app.services.solution_export.render import render_pdf

from test_requirements import DDL, DOCUMENT, analysis_project
from test_solutions import complete_analyses, completion, solution_draft_payload, solution_payload


def test_exports_saved_solution_as_native_documents_without_model_call(analysis_project, monkeypatch):
    client, _ = analysis_project
    project = client.post("/api/projects", json={"name": "中文订单日报"}).json()
    path = f"/api/projects/{project['id']}"
    assert client.get(path + "/solution/export/pdf").status_code == 404
    assert client.put(path + "/sources/document", json={"text": DOCUMENT}).status_code == 200
    assert client.put(path + "/sources/metadata", json={"text": DDL}).status_code == 200
    complete_analyses(client, path, monkeypatch)
    draft = solution_draft_payload()
    draft["technology_selection"][0]["component"] = "计算与存储引擎"
    for component, technology in (("目标数据库", "PostgreSQL"), ("调度工具", "Airflow")):
        draft["technology_selection"].append({
            "component": component, "technology": technology, "basis": "ai_recommendation",
            "rationale": "满足日报处理要求", "conditions": [],
        })
    monkeypatch.setattr(deepseek, "complete_structured", lambda *args, **kwargs: completion(draft))
    original = client.post(path + "/solution/generate").json()
    assert original["run"]["status"] == "succeeded"
    assert original["document"]["title"] == "中文订单日报技术方案"
    assert original["document"]["document_version"] == "V1.0"
    assert original["document"]["status"] == "design_draft"

    def unexpected(*args, **kwargs):
        raise AssertionError("Document export must not invoke the model")

    monkeypatch.setattr(deepseek, "complete_structured", unexpected)
    delivery = {
        "requirement_number": "REQ-101", "requirement_version": "R2", "developer_name": "开发人员张三",
        "reviewer_name": "评审人员李四", "document_version": "V1.2",
    }
    assert client.put(path + "/solution/document", json={
        **delivery, "project_name": "更新后的订单日报", "engines": {},
    }).status_code == 200
    assert client.get(path).json()["name"] == "更新后的订单日报"
    refreshed = client.get(path + "/solution").json()
    assert refreshed["result"] == original["result"] and not refreshed["stale"]
    assert refreshed["run"] == original["run"]
    assert refreshed["document"]["generated_at"] == original["document"]["generated_at"]
    assert all(refreshed["document"][key] == value for key, value in delivery.items())
    assert refreshed["parameters"] == original["parameters"]
    assert refreshed["document"]["engines"] == {
        "target_storage": "PostgreSQL", "compute_engine": draft["technology_selection"][0]["technology"],
        "scheduler": "Airflow",
    }
    exports = {}
    for ext in ("docx", "pdf", "md"):
        response = client.get(path + f"/solution/export/{ext}")
        assert response.status_code == 200
        assert f"更新后的订单日报-技术方案.{ext}" in unquote(response.headers["Content-Disposition"])
        exports[ext] = response.content

    word = Document(BytesIO(exports["docx"]))
    headings = [p.text for p in word.paragraphs if p.style.name == "Heading 1"]
    assert headings[:3] == ["一、基本信息", "二、方案概要", "三、技术选型"]
    assert len(headings) == 11 and headings[-1] == "十一、设计假设与风险"
    assert word.core_properties.title == "更新后的订单日报技术方案"
    base_rows = [[cell.text for cell in row.cells] for row in word.tables[0].rows]
    assert base_rows[0] == ["信息项", "内容"]
    assert [label for label, _ in base_rows[1:]] == [
        "项目名称", "需求单号", "需求版本", "存储引擎", "计算引擎", "调度引擎",
        "大数据开发人员", "技术评审人员", "文档版本", "编写时间",
    ]
    assert dict(base_rows)["存储引擎"] == "PostgreSQL"
    assert all(value in dict(base_rows).values() for value in delivery.values())
    assert any(cell.text == "同一业务日的任务串行写入。" for table in word.tables for row in table.rows for cell in row.cells)
    assert len(word.inline_shapes) == 2
    assert any(cell.text == "待测试" for table in word.tables for row in table.rows for cell in row.cells)
    assert any("执行顺序" in cell.text or cell.text == "顺序" for table in word.tables for cell in table.rows[0].cells)
    assert all("tblHeader" in table.rows[0]._tr.xml for table in word.tables)
    risk_header = ["编号", "待确认事项", "当前采用方案", "潜在影响", "风险等级"]
    risk = original["result"]["assumptions_and_risks"][0]
    risk_row = [risk[key] for key in ("id", "open_question", "adopted_approach", "potential_impact")] + ["高"]
    assert [[cell.text for cell in row.cells] for row in word.tables[-1].rows] == [risk_header, risk_row]

    pdf = PdfReader(BytesIO(exports["pdf"]))
    text = "".join(page.extract_text() for page in pdf.pages)
    assert "更新后的订单日报" in text and "部署与回滚" in text and "待测试" in text
    assert all(value in text for value in (*delivery.values(), "一、基本信息", "三、技术选型", "编写时间"))
    assert len(pdf.pages) > 1
    assert sum(len(page.images) for page in pdf.pages) >= 2
    assert "第 1 /" in " ".join(pdf.pages[0].extract_text().split())
    assert any(
        all(value in "".join(page.extract_text().split()) for value in [*risk_header, *risk_row])
        for page in pdf.pages
    )

    md = exports["md"].decode("utf-8")
    assert md.count("\n## ") == 11
    assert "更新后的订单日报" in md and "| 信息项 | 内容 |" in md and "待测试" in md
    assert md.count("```mermaid") == 2
    assert '["读取明细<br/>orders"]' in md
    assert '["聚合计算<br/>aggregation"]' in md
    assert '["写入日报<br/>example_daily"]' in md
    assert "| 组件 | 选型 | 来源 | 理由 | 适用条件 |" in md
    assert all(value in md for value in (*delivery.values(), "一、基本信息", "三、技术选型", "编写时间"))
    assert md.count("同一业务日的任务串行写入。") == 1
    assert f"| {' | '.join(risk_header)} |" in md
    assert f"| {' | '.join(risk_row)} |" in md
    assert "技术参数" not in md

    updated = client.put(path + "/solution/document", json={
        **delivery, "project_name": "更新后的订单日报", "engines": {"scheduler": "DolphinScheduler"},
    }).json()
    assert updated["stale"] and updated["result"] == original["result"]
    assert updated["run"] == original["run"]
    assert updated["parameters"]["scheduler"] == "DolphinScheduler"
    assert updated["document"]["engines"]["scheduler"] == "DolphinScheduler"
    stale_export = client.get(path + "/solution/export/md").text
    assert "| 调度引擎 | DolphinScheduler |" in stale_export
    assert "需重新生成" in stale_export


def test_saved_risks_keep_original_assumption_and_unrated_level():
    saved = solution_payload()
    saved["assumptions_and_risks"] = [{
        "assumption": "按自然日汇总",
        "missing_conditions": ["业务时区", "日切边界"],
        "risk": "日期归属偏差",
        "handling": "联系业务确认",
    }]

    risk = read_saved_result(saved).assumptions_and_risks[0]

    assert risk.model_dump() == {
        "id": "A01",
        "open_question": "业务时区；日切边界",
        "adopted_approach": "按自然日汇总",
        "potential_impact": "日期归属偏差",
        "risk_level": None,
    }


def test_legacy_architecture_resolves_table_names_and_keeps_two_lines_in_export_image():
    saved = solution_payload()
    flow = saved["data_architecture"]["flow"]
    flow["nodes"][0]["description"] = "从 orders 表读取订单。"
    flow["nodes"][-1]["description"] = "将汇总结果写入 example_daily。"
    for node in flow["nodes"]:
        node.pop("technical_name")

    architecture = read_saved_result(saved).data_architecture

    assert [node.technical_name for node in architecture.flow.nodes] == ["orders", "aggregation", "example_daily"]
    png, _, _ = graph_png(architecture.flow)
    with Image.open(BytesIO(png)) as image:
        assert (82, 102, 178) in image.crop((310, 37, 530, 58)).getdata()


def test_pdf_repeats_table_header_across_multiple_pages():
    table = Table(("编号", "检查项"), [(str(n), f"中文自测项第 {n} 组") for n in range(180)])
    document = SolutionDocument(
        "分页项目", "数据工程技术方案",
        [Section("自测与验收", [table])], None,
    )

    pdf = PdfReader(BytesIO(render_pdf(document)))

    assert len(pdf.pages) >= 3
    assert all("检查项" in page.extract_text() for page in pdf.pages)
    assert "中文自测项第 179 组" in pdf.pages[-1].extract_text()


@pytest.mark.parametrize("combined_operations", [True, False])
def test_legacy_saved_solution_can_be_opened_without_claiming_tests_passed(combined_operations):
    old = solution_payload()
    old["solution_overview"] = {"summary": "旧版整体思路", "goals": ["旧版目标"], "scope": [], "implementation": []}
    for item in old["technology_selection"]:
        item.pop("basis")
    old["processing_design"] = [
        {"mode": mode, "status": "proposed", "design": "旧版处理设计", "conditions": [],
         "write_strategy": "按业务键写入"}
        for mode in ("full", "incremental", "recompute", "idempotency", "recovery")
    ]
    if combined_operations:
        orchestration = old.pop("orchestration_design")
        quality = old.pop("data_quality_and_operations")
        old.pop("testing_and_acceptance")
        old.pop("deployment_and_rollback")
        old["orchestration_and_operations"] = {
            **{key: orchestration[key] for key in ("flow", "schedule")},
            **{key: quality[key] for key in ("quality_checks", "monitoring", "alerts")},
        }

    result = read_saved_result(old)

    assert result.solution_overview.solution_summary == "旧版整体思路"
    assert result.orchestration_design.flow.nodes[0].id == "check"
    assert result.processing_design.field_calculations == []
    assert result.processing_design.common_mechanisms.write_strategy == "按业务键写入"
    assert [scenario.mode for scenario in result.processing_design.scenarios] == [
        "initialization", "routine", "historical_recompute",
    ]
    if combined_operations:
        assert result.testing_and_acceptance.scenarios == []
        assert result.deployment_and_rollback.deployment_steps == []
    else:
        assert all(case.actual_result == "pending" for case in result.testing_and_acceptance.scenarios)


def test_parallel_diagram_nodes_have_visible_spacing():
    flow = FlowGraph(
        nodes=[FlowNode(id=node, label="并行任务", description="并行执行") for node in ("a", "b", "c")],
        edges=[],
    )
    png, _, _ = graph_png(flow)
    with Image.open(BytesIO(png)) as image:
        assert image.getpixel((140, 25)) != (255, 255, 255)
        assert image.getpixel((280, 25)) == (255, 255, 255)
        assert image.getpixel((560, 25)) == (255, 255, 255)
