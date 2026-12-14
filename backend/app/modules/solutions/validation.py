from collections import deque
import re
from typing import get_args

from app.modules.requirements.context import SourceContext

from .schemas import FieldCalculation, FlowEdge, FlowGraph, FlowNode, OrchestrationDesign, OrchestrationTask, SolutionDraft, SolutionResult, TestCategory


def validate_flow(flow: FlowGraph) -> dict[str, int]:
    downstream = {node.id: [] for node in flow.nodes}
    in_degree = dict.fromkeys(downstream, 0)
    if len(downstream) != len(flow.nodes):
        raise ValueError("流程图的节点 ID 必须唯一。")
    links = set()
    for edge in flow.edges:
        if edge.source not in downstream or edge.target not in downstream:
            raise ValueError("流程图连线引用了不存在的节点。")
        link = (edge.source, edge.target)
        if link in links:
            raise ValueError("请合并重复的流程图连线。")
        links.add(link)
        downstream[edge.source].append(edge.target)
        in_degree[edge.target] += 1
    ready = deque(node for node, count in in_degree.items() if count == 0)
    visited = 0
    order = dict.fromkeys(downstream, 1)
    while ready:
        node = ready.popleft()
        visited += 1
        for target in downstream[node]:
            order[target] = max(order[target], order[node] + 1)
            in_degree[target] -= 1
            if in_degree[target] == 0:
                ready.append(target)
    if visited != len(flow.nodes):
        raise ValueError("流程图存在循环依赖，请用配置说明描述重试或恢复。")
    return order



def assemble_solution(draft: SolutionDraft) -> SolutionResult:
    orchestration = draft.orchestration_design
    flow = FlowGraph(
        nodes=[FlowNode(id=task.id, label=task.name, description=task.task_type) for task in orchestration.tasks],
        edges=[
            FlowEdge(source=dependency, target=task.id, label=None)
            for task in orchestration.tasks for dependency in task.dependencies
        ],
    )
    order = validate_flow(flow)
    flow.nodes.sort(key=lambda node: order[node.id])
    tasks = [
        OrchestrationTask(**task.model_dump(), execution_order=order[task.id])
        for task in sorted(orchestration.tasks, key=lambda task: order[task.id])
    ]
    architecture = draft.data_architecture
    source_names = {entry.table.name for entry in architecture.source_inputs}
    physical_names = {table.name for table in draft.physical_data_models}
    architecture_nodes = []
    for node in architecture.flow.nodes:
        if not re.search(r"[\u3400-\u9fff]", node.label) or len(node.label.splitlines()) != 1:
            raise ValueError("数据架构节点须使用单行中文业务动作。")
        if node.kind == "process":
            if node.table_name is not None:
                raise ValueError("数据架构的处理节点不可填写表名。")
            technical_name = node.id
        else:
            tables = source_names if node.kind == "source" else physical_names
            if node.table_name not in tables:
                raise ValueError("数据架构节点引用了未定义的源表或物理表。")
            technical_name = node.table_name
        architecture_nodes.append({
            **node.model_dump(exclude={"kind", "table_name"}),
            "technical_name": technical_name,
        })
    return SolutionResult(
        **draft.model_dump(exclude={"data_architecture", "orchestration_design", "assumptions_and_risks"}),
        data_architecture={
            **architecture.model_dump(exclude={"flow"}),
            "flow": {"nodes": architecture_nodes, "edges": architecture.flow.edges},
        },
        orchestration_design=OrchestrationDesign(flow=flow, schedule=orchestration.schedule, tasks=tasks),
        assumptions_and_risks=[
            {"id": f"A{index:02d}", **item.model_dump()}
            for index, item in enumerate(draft.assumptions_and_risks, 1)
        ],
    )


def validate_solution(context: SourceContext, result: SolutionResult) -> None:
    validate_flow(result.data_architecture.flow)
    if {case.category for case in result.testing_and_acceptance.scenarios} != set(get_args(TestCategory)):
        raise ValueError("自测须覆盖正常业务、边界条件、历史变更及异常恢复。")
    for source in result.data_architecture.source_inputs:
        if set(source.fields).difference(column.name for column in context.columns_for(source.table)):
            raise ValueError("技术方案引用了元数据中不存在的源字段。")

    if any(choice.basis is None for choice in result.technology_selection):
        raise ValueError("技术选型须标明已知环境或 AI 推荐。")
    scenarios = result.processing_design.scenarios
    if len({scenario.mode for scenario in scenarios}) != len(scenarios):
        raise ValueError("相同的处理场景只保留一项，共用机制统一说明。")

    targets = {table.name: {field.name for field in table.fields}
               for table in result.physical_data_models if table.role == "target"}
    calculations: dict[tuple[str, str], FieldCalculation] = {}
    for item in result.processing_design.field_calculations:
        key = (item.target_table, item.target_field)
        fields = targets.get(item.target_table)
        if fields is None:
            raise ValueError(f"核心计算 {item.target_table}.{item.target_field} 引用了未定义的目标表。请核对物理模型中的表名和角色。")
        if item.target_field not in fields:
            raise ValueError(f"核心计算引用了未定义的目标字段 {item.target_table}.{item.target_field}。请核对物理模型中的字段名。")
        existing = calculations.get(key)
        if existing is not None:
            if existing != item:
                raise ValueError(f"核心计算 {item.target_table}.{item.target_field} 有多条不同定义。请合并为一条计算规则。")
            continue
        if item.target_field in item.target_dependencies or set(item.target_dependencies).difference(fields):
            raise ValueError("核心计算的目标依赖须引用同表其他已定义字段。")
        for entry in item.sources:
            if not any(column.name == entry.field for column in context.columns_for(entry.table)):
                raise ValueError("核心计算引用了元数据中不存在的源字段。")
        calculations[key] = item
    result.processing_design.field_calculations = list(calculations.values())

    if len({table.name for table in result.physical_data_models}) != len(result.physical_data_models):
        raise ValueError("物理数据模型中的表名必须唯一。")
    for table in result.physical_data_models:
        fields = {field.name for field in table.fields}
        if len(fields) != len(table.fields):
            raise ValueError("同一物理表的字段名必须唯一。")
        if len({index.name for index in table.indexes}) != len(table.indexes):
            raise ValueError("同一物理表的索引名必须唯一。")
        keys = [table.primary_key, *(index.fields for index in table.indexes)]
        if table.partition is not None:
            keys.append(table.partition.fields)
        if any(set(key).difference(fields) or len(set(key)) != len(key) for key in keys):
            raise ValueError("主键、索引和分区必须引用本表内已定义且不重复的字段。")
