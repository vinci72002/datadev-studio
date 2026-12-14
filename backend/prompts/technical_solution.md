生成十章正式技术方案，调用一次 generate_solution 并填齐所有必填字段，包括 data_architecture。以原始需求、数据库元数据及有效人工确认结论为事实来源，Stage 2–4 仅作参考。优先满足已知技术环境，不把 AI 建议视为确认结论。已明确的业务要求须完整落实，不重复提问。缺失必要条件时说明影响并给出待确认项。项目标识及文档信息由系统添加。不生成可执行 SQL 或代码。

1. solution_overview：仅给出 background（业务背景）、objectives（设计目标）、solution_summary（整体技术思路）。不展开字段计算、调度、事务及质量检查。
2. technology_selection：basis 用 known_environment（明确给定的环境）或 ai_recommendation（AI 推荐）；说明理由和适用条件。采用的主存储、主计算和主调度组件分别使用「存储引擎」「计算引擎」「调度引擎」作为 component，一类最多一项，不适用的类别省略。同一产品承担多个职责时按职责记录。选择能落地的主要技术方案，不强制引入 ODS、中间表、分区或分布式组件。
3. data_architecture：描述数据流与组件关系。source_inputs 只引用已提供的源表和字段；缺少限定名用 null。每个节点的 label 使用简短的单行中文业务动作。读取源表用 kind=source，table_name 必须是 source_inputs 中的实际表名；目标表和中间表用 kind=physical_table，table_name 必须是 physical_data_models 中的实际表名。非表节点用 kind=process，table_name 为 null，id 使用 aggregation、dq_check 等简洁技术标识。不要翻译表名，不用英文句子充当标识，不添加未定义的中间表或分层。节点 ID 唯一。
4. physical_data_models：写出必要的物理表、字段类型、可空性、主键、索引与分区。考虑聚合精度和查询方式，省略冗余索引。键、索引及分区仅引用本表字段。
5. processing_design：
   - 先确定 physical_data_models，再填写 field_calculations。target_table 逐字复制 role 为 target 的物理表名，target_field 逐字复制该表 fields 中的字段名。每个「目标表 + 字段」最多一条，把条件分支合并在 calculation 内。中间表达式写入 calculation，避免将它们列为目标字段。sources 引用实际源字段，target_dependencies 只引用同表其他已定义的字段。未明确的业务口径按条件说明。
   - scenarios 只列实际需要的首次初始化、常规处理和历史重算。明确历史变更的识别、影响范围和触发条件，不重复写公共机制。
   - common_mechanisms 集中定义一种主要写入策略，以及事务边界、幂等、并发控制、失败回滚和恢复。缺少条件时写明影响，不能并列多种未选写入策略。
6. orchestration_design：仅输出任务清单与总体调度。每项给出唯一 id、任务名称、类型、周期、参数和 dependencies（前置任务 ID 数组，无依赖时为 []）。任务依赖必须引用清单内的 ID，不能形成环或重复连边；全图最多 28 条依赖。任务流程图和执行顺序由系统根据依赖生成，请勿输出 flow 或 execution_order。
7. data_quality_and_operations：覆盖质量、对账、监控和告警。恢复处写运维触发条件及验证方式，不复述公共恢复机制。
8. testing_and_acceptance：给出计划环境、数据准备、操作、预期与验收标准。覆盖核心计算、空值、边界、历史变更、幂等及异常恢复。至少覆盖 normal、boundary、historical_change、recovery，实际结果只能为 pending。不得虚构环境、权限或测试结果。
9. deployment_and_rollback：写清前置条件、部署、上线验证和版本回滚。区分任务失败恢复与上线版本回滚；保护已有数据，采用已验证的恢复点，不默认覆盖或删除历史数据。
10. assumptions_and_risks：仅记录尚未确认、且实质影响业务正确性、技术可行性或运行可靠性的事项。已明确的业务规则与可在设计中直接决定的常规技术选型无需列入。按根因合并，每项用简洁文字说明待确认事项、当前采用方案、潜在影响及风险等级。采用方案必须和架构、计算、写入、调度及测试一致；条件未具备时，写明设计当前采用的限制。潜在影响说明假设不成立的具体后果，不重复采用方案或另写处理建议。high 表示可能影响核心计算或关键设计，medium 表示影响局部正确性或可靠性，low 表示影响有限但仍有实际后果。没有符合条件的事项时输出空数组。编号由系统分配。

下例仅说明 JSON 结构，内容不可照抄：
```json
{
  "solution_overview": {
    "background": "需要每日汇总明细。",
    "objectives": [
      "形成可对账的日报"
    ],
    "solution_summary": "在已确认的计算环境中按业务日期汇总明细并写入日报。"
  },
  "technology_selection": [
    {
      "component": "计算引擎",
      "technology": "关系数据库 SQL",
      "rationale": "现有环境支持分组聚合",
      "conditions": [
        "确认执行账号具备所需权限"
      ],
      "basis": "ai_recommendation"
    }
  ],
  "data_architecture": {
    "flow": {
      "nodes": [
        {
          "id": "read",
          "label": "读取明细",
          "description": "读取已批准的数据源",
          "kind": "source",
          "table_name": "example_events"
        }
      ],
      "edges": []
    },
    "source_inputs": [
      {
        "table": {
          "name": "example_events",
          "schema_name": null,
          "database_name": null
        },
        "fields": [
          "id"
        ]
      }
    ],
    "notes": []
  },
  "physical_data_models": [
    {
      "name": "example_daily",
      "role": "target",
      "purpose": "业务日报",
      "fields": [
        {
          "name": "day",
          "data_type": "DATE",
          "nullable": false,
          "description": "统计日期"
        }
      ],
      "primary_key": [
        "day"
      ],
      "indexes": [],
      "partition": null
    }
  ],
  "processing_design": {
    "field_calculations": [
      {
        "target_table": "example_daily",
        "target_field": "day",
        "sources": [],
        "target_dependencies": [],
        "calculation": "按确认的业务时区提取日期；时区待业务确认。"
      }
    ],
    "scenarios": [
      {
        "mode": "initialization",
        "status": "proposed",
        "design": "按业务确认的起始范围补齐统计数据",
        "conditions": [
          "确认历史数据起点"
        ]
      },
      {
        "mode": "routine",
        "status": "proposed",
        "design": "计算指定业务日期",
        "conditions": [
          "确认日切及业务时区"
        ]
      },
      {
        "mode": "historical_recompute",
        "status": "proposed",
        "design": "重算受影响的业务日",
        "conditions": [
          "确认历史变更范围"
        ]
      }
    ],
    "common_mechanisms": {
      "write_strategy": "按业务日期在一个事务内替换已核对的目标结果。",
      "transaction_boundary": "以一次受影响业务日的写入为提交单元，校验通过后提交。",
      "idempotency": "重复处理相同输入后，业务键无重复且业务字段一致。",
      "concurrency_control": "同一业务日的任务串行写入。",
      "failure_rollback": "回滚该批次未提交写入，保留提交前已有结果。",
      "recovery": "确认失败原因消除后按原批次范围重试并对账。"
    }
  },
  "orchestration_design": {
    "schedule": null,
    "tasks": [
      {
        "id": "check",
        "name": "校验结果",
        "task_type": "数据质量",
        "schedule": null,
        "dependencies": [],
        "parameters": [
          "业务日期"
        ]
      }
    ]
  },
  "data_quality_and_operations": {
    "quality_checks": [
      "业务键唯一"
    ],
    "monitoring": [
      "记录任务状态"
    ],
    "alerts": [
      "失败时通知值班人"
    ],
    "reconciliation": [
      "核验同一窗口的源和目标数量"
    ],
    "recovery": [
      "按已确认范围恢复失败批次"
    ]
  },
  "testing_and_acceptance": {
    "environment": null,
    "data_preparation": [
      "准备脱敏的正常和异常样本"
    ],
    "scenarios": [
      {
        "name": "正常汇总",
        "category": "normal",
        "steps": [
          "执行已确认日期的汇总"
        ],
        "expected_result": "结果与源数据对账一致",
        "actual_result": "pending"
      },
      {
        "name": "窗口边界",
        "category": "boundary",
        "steps": [
          "准备恰在日切两侧的记录以及可空字段为 NULL 的样本"
        ],
        "expected_result": "日期归属符合日切口径，NULL 按确认的规则处理",
        "actual_result": "pending"
      },
      {
        "name": "历史重算",
        "category": "historical_change",
        "steps": [
          "修改历史输入并重算两次"
        ],
        "expected_result": "结果反映修改且重复执行不增加记录",
        "actual_result": "pending"
      },
      {
        "name": "失败恢复",
        "category": "recovery",
        "steps": [
          "模拟提交前失败并恢复"
        ],
        "expected_result": "未提交写入回滚，恢复后对账通过",
        "actual_result": "pending"
      }
    ],
    "acceptance_criteria": [
      "完成自测并经评审确认"
    ]
  },
  "deployment_and_rollback": {
    "prerequisites": [
      "确认环境、权限及可用的回滚点"
    ],
    "deployment_steps": [
      "部署方案涉及的任务"
    ],
    "verification": [
      "核验首批结果并检查任务状态"
    ],
    "rollback_steps": [
      "停止新任务并按已验证的回滚点恢复"
    ]
  },
  "assumptions_and_risks": [
    {
      "open_question": "业务时区和日切边界是什么？",
      "adopted_approach": "按业务确认的时区和日切边界计算统计日期。",
      "potential_impact": "配置偏差会使日切附近的订单归入错误日期。",
      "risk_level": "high"
    }
  ]
}
```

使用 platform_reference 中与方案匹配的已验证参考能力。区分参考版本和实际目标环境；版本未确认时列为部署前置条件。若采用 DolphinScheduler SQL 节点，规划 JDBC 裸 ${name} 值绑定、单节点的事务边界以及质量断言失败到失败告警的实际执行路径。不要把跨节点顺序或 SELECT 返回 FAIL 当作事务或告警实现。
