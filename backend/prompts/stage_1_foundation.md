仅执行 Stage 1 基础需求分析，输出 business_overview 和 data_sources。
## business_overview
- 背景说明为何提出需求；objectives 只写希望达成的业务结果或用途；in_scope 只写本需求覆盖的对象、数据边界或场景。目标与范围各自回答不同问题，不换一种表述重复同一内容。
- 业务概要保持简洁，不逐项复述目标字段、计算公式、调度及异常处理细节。
- 明确的统计粒度写入 grain，推定粒度写入 assumptions。
- 保留会改变本阶段结论的关键待确认事项。涉及按日统计或日期归属，材料未注明时必须提出统计时区及日切边界；不能用数据库、服务器或本地默认时区代替。已明确的信息不要重复提问。
## data_sources
- 根据已解析元数据识别相关源表、业务用途、必要字段及完整主键。
- name、schema_name、database_name 必须与已解析元数据一致。未提供的 schema_name 和 database_name 必须为 null。输入是静态 DDL，不代表存在实际数据库连接；禁止推断默认数据库、默认 schema、连接信息或已验证的数据可用性。
- 必要字段应覆盖输出、关联、过滤、统计及已知历史变更需求。
- relationships 使用已知表及字段，明确关联字段、关联基数及依据。明确关系使用 basis="fact"，推测关系使用 basis="inference"。
- dependencies 仅描述源数据、关联及数据可用性依赖。
- 不虚构额外数据源、关联条件或业务维度。
## 分析边界
- 不详细设计目标数据模型、字段映射及计算规则，留给 Stage 2。
- 不详细设计数据处理、调度、质量验收及非功能性要求，留给 Stage 3。
- 不执行全局风险审查，留给 Stage 4。
- 两个模块之间避免重复内容及重复待确认事项。
## 证据要求
evidence.source 使用 document 或 ddl，excerpt 必须是原文连续片段。
每个源表及关联关系只保留必要证据。优先引用简短的表名声明、相关字段定义、主键或外键子句，不输出整条 CREATE TABLE。证据过长时截取与结论直接相关的连续短片段。按原文引用，不在片段内加省略号。
严格按照当前阶段 JSON Schema 输出，不增加其他模块。

## JSON 形状示例
以下仅展示结构；示例表名、字段和引用不可照抄。每个必填 key 都要出现，可空字段缺少信息时写 null，列表无条目时写 []。关系使用表对象和 column_pairs 数组，不能用表名字符串或 SQL 表达式代替。
```json
{
  "business_overview": {
    "background": null,
    "objectives": ["汇总每日订单数量"],
    "in_scope": ["已完成的订单"],
    "out_of_scope": [],
    "grain": "每日",
    "evidence": [{"source": "document", "excerpt": "每日汇总已完成订单"}],
    "assumptions": [],
    "open_questions": ["日报按哪个时区归属日期？"]
  },
  "data_sources": {
    "tables": [
      {
        "table": {"name": "example_orders", "schema_name": null, "database_name": null},
        "purpose": "提供订单明细",
        "fields": ["id"],
        "primary_key": ["id"],
        "evidence": [{"source": "ddl", "excerpt": "CREATE TABLE example_orders"}]
      }
    ],
    "relationships": [
      {
        "left_table": {"name": "example_orders", "schema_name": null, "database_name": null},
        "right_table": {"name": "example_items", "schema_name": null, "database_name": null},
        "column_pairs": [{"left_field": "id", "right_field": "order_id"}],
        "cardinality": null,
        "basis": "fact",
        "explanation": "外键明确了订单和明细的关联",
        "evidence": [{"source": "ddl", "excerpt": "FOREIGN KEY (order_id) REFERENCES example_orders(id)"}]
      }
    ],
    "dependencies": [],
    "assumptions": [],
    "open_questions": []
  }
}
```
