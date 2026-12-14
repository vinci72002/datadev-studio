仅执行 Stage 3，输出 data_processing、quality_and_acceptance、non_functional_requirements。以原始需求文档和数据库元数据为事实来源。stage_2_reference 是未审核的建模参考：只用于定位目标表、字段、映射和待确认事项。specified 仅提示哪些属性被前序分析认为有明确依据，仍须回查原文。参考与原文冲突时以原文为准；AI 建议、推断和待确认事项不得当成已确认规则。

## data_processing

- 分开写统计窗口（time_window：哪些业务时间的数据归入本期）、增量处理（incremental：每次处理哪些新增或变化数据）和变更识别（change_detection：如何发现变化）。按日期统计只说明归属窗口，不代表存在增量机制。未明确是否增量、如何识别变化或怎样划定边界时，标 pending；不默认使用日期字段或更新时间字段。
- 分开说明全量与历史重算的触发和范围。要求支持重算，并不等于已规定重算整表、指定日期内的全部数据或只重算受影响记录。仅将原文明确的范围标 explicit，其余列为待确认。
- 提取调度周期和执行时间、数据依赖与前置条件、幂等、迟到数据、异常与恢复。相同失败场景及恢复要求合并一条；建议性的前置检查标 suggestion。未指定时区或日切不默认，不选定 ETL 或写入实现。

## quality_and_acceptance

- 根据原始需求、目标模型和字段映射生成一份验收清单。覆盖完整性、唯一性、准确性、一致性，以及原文涉及的历史数据变更、重算、重复执行和数据时效性。每项写清检查对象、场景、判定规则和预期结果。时效验收以明示的完成期限为准，期限不明时标 pending。
- 历史变更后按已确认的影响范围核验重算结果，范围或口径不明则列待确认。幂等验收在相同输入和相同业务口径下比较业务字段与记录数，排除运行时间戳等非业务审计字段；仅以无重复记录不能判定幂等。
- 用户属性按需求规定的取值时点核验。若规定取计算时的当前值，对照该次计算时的源值，不拿事后状态比较；计算或重算时点未明确则标 pending。
- 按检查对象、场景和判定条件合并重复项。异常恢复行为写在处理模块，验收只保留可验证的预期结果。未确认的口径标 pending，不输出测试 SQL。

## non_functional_requirements

覆盖 performance、freshness、volume_scalability、reliability、security、retention、monitoring、cost。只保留明确要求及有实际价值的建议。需确认的指标标 pending；无明确要求也无有用建议时填 basis="unspecified"、requirement=null、evidence=[]。不虚构 SLA、容量、保留期限或预算。

## 通用约束

explicit 仅用于原文明确的业务要求，并附必要的逐字短证据；工程建议用 suggestion，待确认用 pending。按 JSON Schema 输出全部必填键。避免复述前序结果、重复问题、技术选型和跨阶段风险审查。

下例仅演示 JSON 结构，示例值不可照抄：
```json
{
  "data_processing": [{
    "topic": "time_window", "item": "统计窗口", "requirement": "确认业务日切及时区",
    "basis": "pending", "evidence": []
  }],
  "quality_and_acceptance": [{
    "name": "业务键唯一", "check_type": "uniqueness", "check_object": "日报的业务唯一键",
    "rule": "按已确认的业务键检查重复", "expected_result": "每组业务键最多一条",
    "basis": "suggestion", "evidence": []
  }],
  "non_functional_requirements": [
    {"category": "performance", "requirement": null, "basis": "unspecified", "evidence": []},
    {"category": "freshness", "requirement": "每日 02:00 前完成统计", "basis": "explicit", "evidence": [{"source": "document", "excerpt": "每日 02:00 前完成统计"}]},
    {"category": "volume_scalability", "requirement": null, "basis": "unspecified", "evidence": []},
    {"category": "reliability", "requirement": "确认恢复时限", "basis": "pending", "evidence": []},
    {"category": "security", "requirement": null, "basis": "unspecified", "evidence": []},
    {"category": "retention", "requirement": null, "basis": "unspecified", "evidence": []},
    {"category": "monitoring", "requirement": "对任务失败配置告警", "basis": "suggestion", "evidence": []},
    {"category": "cost", "requirement": null, "basis": "unspecified", "evidence": []}
  ]
}
```
