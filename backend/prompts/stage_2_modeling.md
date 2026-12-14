仅执行 Stage 2 核心业务建模。输出 target_data_models 和 mapping_and_calculation。依据原始需求文档及数据库元数据独立建模，不展开调度、数据质量、技术选型或实现。

## 目标数据模型
- 覆盖需求涉及的每张目标表。给出名称、业务用途、数据粒度、业务唯一键及目标字段。唯一键使用该表字段名数组，未确定时用 null。
- 每个字段包含 name、data_type、nullable、meaning、specified、evidence。data_type 是建议逻辑类型，nullable 取 true、false 或 null（待确认），不生成物理建表 SQL。
- 每个表和字段的 specified 只列明确写在需求中的属性名，并附短证据。未列入 specified 的已知值是 AI 设计建议，无法判断的值用 null。不要虚构业务输出字段。

## 字段映射与计算规则
- 对 target_data_models 中的每张表提供一个 tables 条目，target_table 与表名完全一致。table_rules 集中过滤 filter、关联 join、聚合 grouping 及其他全表规则 other，每条说明 logic。
- 每个目标字段恰好提供一条 field_mappings。DIRECT 为直接取值，LOOKUP 为关联取值，AGGREGATE 为聚合计算，DERIVED 为表达式派生，SYSTEM 为系统生成。calculation 只描述当前字段的取值或计算，不重复表级过滤、关联和聚合粒度。
- source_fields 每项由 table 对象与 field 组成。源表的 name、schema_name、database_name 和字段必须与元数据一致，缺失的限定名用 null。依赖同表其他目标字段的 DERIVED 映射写入 target_dependencies；未使用的列表填 []。
- 计算口径未明确时填 open_question，确知的部分可以保留。未知映射类型和计算逻辑使用 null。表级问题填表内 open_questions，跨表事项填 mapping_and_calculation.open_questions。无法识别目标表时输出两个空表列表并提出待确认事项。不要擅定统计时区、退款口径、NULL 处理或系统时间。
- 从已保存的 document 或原始 ddl 逐字复制直接支持结论的连续短片段。保留大小写、标点及引号，source 指向实际出处。不要引用解析后的 tables、改写或拼接原文。无直接证据时填 evidence: []，也不要将该设计项列入 specified。严格使用给定 JSON Schema，所有必填键都要出现。

## JSON 形状示例
下例仅演示嵌套结构，字段、表名和证据不得照抄。
```json
{
  "target_data_models": [{
    "name": "example_daily",
    "purpose": "汇总明细",
    "grain": "每日",
    "unique_key": ["day"],
    "specified": ["name"],
    "evidence": [{"source": "document", "excerpt": "输出 example_daily"}],
    "fields": [{
      "name": "day", "data_type": "DATE", "nullable": null, "meaning": "统计日期",
      "specified": [], "evidence": []
    }]
  }],
  "mapping_and_calculation": {
    "tables": [{
      "target_table": "example_daily",
      "table_rules": [{"kind": "grouping", "logic": "按统计日期分组", "evidence": []}],
      "field_mappings": [{
        "target_field": "day",
        "source_fields": [{"table": {"name": "example_events", "schema_name": null, "database_name": null}, "field": "created_at"}],
        "target_dependencies": [], "mapping_type": "DERIVED",
        "calculation": "取业务日期", "open_question": "需确认统计时区", "evidence": []
      }],
      "open_questions": []
    }],
    "open_questions": []
  }
}
```
