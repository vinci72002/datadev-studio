from dataclasses import dataclass
from zoneinfo import ZoneInfo

from app.modules.solutions.schemas import FlowGraph, SolutionDocumentInfo, SolutionResult

MODE = {"initialization": "首次初始化", "routine": "常规处理", "historical_recompute": "历史重算"}
TECH_BASIS = {"known_environment": "已知环境", "ai_recommendation": "AI 推荐"}
STATUS = {"proposed": "设计建议", "pending": "待确认", "not_applicable": "不适用"}
TEST_CATEGORY = {"normal": "正常业务", "boundary": "边界条件", "historical_change": "历史变更", "recovery": "异常恢复"}
RISK_LEVEL = {"high": "高", "medium": "中", "low": "低", None: "未评定"}


@dataclass(frozen=True)
class Paragraph:
    text: str


@dataclass(frozen=True)
class Table:
    headers: tuple[str, ...]
    rows: list[tuple[str, ...]]


@dataclass(frozen=True)
class Diagram:
    title: str
    flow: FlowGraph


Block = Paragraph | Table | Diagram


@dataclass(frozen=True)
class Section:
    title: str
    blocks: list[Block]


@dataclass(frozen=True)
class SolutionDocument:
    project: str
    title: str
    sections: list[Section]
    notice: str | None



def chapters(document: SolutionDocument):
    numbers = ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一")
    return ((f"{number}、{section.title}", section.blocks)
            for number, section in zip(numbers, document.sections))


def lines(items: list[str], default: str = "未指定") -> str:
    return "\n".join(items) if items else default


def steps(items: list[str]) -> str:
    return lines([f"{index}. {item}" for index, item in enumerate(items, 1)])


def table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> Block:
    return Table(headers, rows) if rows else Paragraph("未提供。")


def make_document(
    info: SolutionDocumentInfo, result: SolutionResult, *, legacy: bool = False, stale: bool = False,
) -> SolutionDocument:
    overview = result.solution_overview
    processing = result.processing_design
    mechanisms = processing.common_mechanisms
    architecture = result.data_architecture
    orchestration = result.orchestration_design
    quality = result.data_quality_and_operations
    testing = result.testing_and_acceptance
    task_names = {task.id: task.name for task in orchestration.tasks}
    deployment = result.deployment_and_rollback
    models: list[Block] = []
    for model in result.physical_data_models:
        role = "目标表" if model.role == "target" else "中间表"
        models += [
            Paragraph(f"{role} {model.name} · {model.purpose}"),
            Table(("字段", "类型", "可空", "说明"), [
                (field.name, field.data_type, "待确认" if field.nullable is None else ("是" if field.nullable else "否"),
                 field.description) for field in model.fields
            ]),
            Table(("约束", "设计"), [
                ("主键", " + ".join(model.primary_key) or "未设置"),
                ("索引", lines([f"{item.name}（{'、'.join(item.fields)}）：{item.purpose}" for item in model.indexes], "未设置")),
                ("分区", f"{'、'.join(model.partition.fields)} · {model.partition.strategy}" if model.partition else "未设置"),
            ]),
        ]
    written_at = info.generated_at.astimezone(ZoneInfo("America/Guatemala")) if info.generated_at else None
    sections = [
        Section("基本信息", [Table(("信息项", "内容"), [
            ("项目名称", info.project_name),
            ("需求单号", info.requirement_number or "未填写"),
            ("需求版本", info.requirement_version or "未填写"),
            ("存储引擎", info.engines.get("target_storage") or "未指定"),
            ("计算引擎", info.engines.get("compute_engine") or "未指定"),
            ("调度引擎", info.engines.get("scheduler") or "未指定"),
            ("大数据开发人员", info.developer_name or "未填写"),
            ("技术评审人员", info.reviewer_name or "未填写"),
            ("文档版本", info.document_version),
            ("编写时间", written_at.strftime("%Y-%m-%d %H:%M:%S UTC%z") if written_at else "尚未生成"),
        ])]),
        Section("方案概要", [
            Paragraph(f"业务背景：{overview.background or '未指定'}"),
            Paragraph(f"设计目标：{lines(overview.objectives)}"),
            Paragraph(f"整体技术实现思路：{overview.solution_summary}"),
        ]),
        Section("技术选型", [table(("组件", "选型", "来源", "理由", "适用条件"), [
            (choice.component, choice.technology, TECH_BASIS.get(choice.basis, "未标明"),
             choice.rationale, lines(choice.conditions))
            for choice in result.technology_selection
        ])]),
        Section("数据架构", [
            Diagram("数据架构流程图", architecture.flow),
            table(("节点", "职责"), [(node.label, node.description) for node in architecture.flow.nodes]),
            table(("源表", "字段"), [
                (".".join(part for part in (source.table.database_name, source.table.schema_name, source.table.name) if part),
                 "、".join(source.fields))
                for source in architecture.source_inputs
            ]),
            *(Paragraph(note) for note in architecture.notes),
        ]),
        Section("物理数据模型", models or [Paragraph("待确认。")]),
        Section("数据处理设计", [
            Paragraph("核心字段计算"),
            table(("目标字段", "来源", "最终采用的计算逻辑"), [
                (f"{item.target_table}.{item.target_field}",
                 "、".join([
                     ".".join(part for part in (
                         item_source.table.database_name, item_source.table.schema_name,
                         item_source.table.name, item_source.field,
                     ) if part)
                     for item_source in item.sources
                 ] + [f"目标字段 {name}" for name in item.target_dependencies]) or "—",
                 item.calculation)
                for item in processing.field_calculations
            ]),
            Paragraph("处理场景"),
            Table(("场景", "状态", "设计", "条件"), [
                (MODE[item.mode], STATUS[item.status], item.design, lines(item.conditions))
                for item in processing.scenarios
            ]),
            Paragraph("公共处理机制"),
            Table(("机制", "设计"), [
                ("写入策略", mechanisms.write_strategy or "未指定"),
                ("事务边界", mechanisms.transaction_boundary or "未指定"),
                ("幂等", mechanisms.idempotency or "未指定"),
                ("并发控制", mechanisms.concurrency_control or "未指定"),
                ("失败回滚", mechanisms.failure_rollback or "未指定"),
                ("恢复", mechanisms.recovery or "未指定"),
            ]),
        ]),
        Section("调度设计", [
            Paragraph(f"总体调度：{orchestration.schedule or '待确认'}"),
            Diagram("任务依赖流程图", orchestration.flow),
            table(("节点", "职责"), [(node.label, node.description) for node in orchestration.flow.nodes]),
            table(("顺序", "任务", "类型", "调度周期", "依赖", "参数"), [
                (str(task.execution_order), task.name, task.task_type, task.schedule or "待确认",
                 "、".join(task_names.get(key, key) for key in task.dependencies) or "—", lines(task.parameters, "—"))
                for task in sorted(orchestration.tasks, key=lambda value: value.execution_order)
            ]),
        ]),
        Section("数据质量与运维", [
            Table(("项目", "设计"), [
                ("数据质量", lines(quality.quality_checks)), ("对账", lines(quality.reconciliation)),
                ("监控", lines(quality.monitoring)), ("告警", lines(quality.alerts)), ("恢复", lines(quality.recovery)),
            ]),
        ]),
        Section("自测与验收", [
            Table(("项目", "计划"), [("测试环境", testing.environment or "待确认"),
                                     ("数据准备", steps(testing.data_preparation)),
                                     ("验收标准", lines(testing.acceptance_criteria))]),
            table(("测试场景", "分类", "操作步骤", "预期结果", "实际结果"), [
                (case.name, TEST_CATEGORY[case.category], steps(case.steps), case.expected_result, "待测试")
                for case in testing.scenarios
            ]),
        ]),
        Section("部署与回滚", [
            Table(("项目", "步骤"), [
                ("部署前置条件", steps(deployment.prerequisites)), ("部署步骤", steps(deployment.deployment_steps)),
                ("上线验证", steps(deployment.verification)), ("回滚", steps(deployment.rollback_steps)),
            ]),
        ]),
        Section("设计假设与风险", [table(("编号", "待确认事项", "当前采用方案", "潜在影响", "风险等级"), [
            (item.id, item.open_question, item.adopted_approach or "—", item.potential_impact, RISK_LEVEL[item.risk_level])
            for item in result.assumptions_and_risks
        ])]),
    ]
    notices = []
    if stale:
        notices.append("此方案基于旧输入，需重新生成后评审。")
    if legacy:
        notices.append("此方案由旧版生成，新章节中缺失的信息待补充。")
    return SolutionDocument(info.project_name, info.title, sections, " ".join(notices) or None)
