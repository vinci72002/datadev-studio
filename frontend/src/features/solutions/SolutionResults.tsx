import { Card, Tag } from 'antd'
import type { ReactNode } from 'react'
import { SolutionFlow } from './SolutionFlow'
import type { SolutionResult } from './solutionApi'

const modeLabels = { initialization: '首次初始化', routine: '常规处理', historical_recompute: '历史重算' }
const techBasis = { known_environment: '已知环境', ai_recommendation: 'AI 推荐' }
const statusLabels = { proposed: '设计建议', pending: '待确认', not_applicable: '不适用' }
const testLabels = { normal: '正常业务', boundary: '边界条件', historical_change: '历史变更', recovery: '异常恢复' }
const riskLevels = { high: '高', medium: '中', low: '低' }

function Notes({ items, ordered = false }: { items: string[]; ordered?: boolean }) {
  if (!items.length) return <span>未指定</span>
  const List = ordered ? 'ol' : 'ul'
  return <List className="solution-notes">{items.map((item, index) => <li key={index}>{item}</li>)}</List>
}

export function SolutionTable({ label, columns, rows }: { label: string; columns: string[]; rows: ReactNode[][] }) {
  if (!rows.length) return <p>未提供。</p>
  return (
    <div className="source-table-scroll model-table-scroll">
      <table aria-label={label}>
        <thead><tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
        <tbody>
          {rows.map((row, index) => <tr key={index}>{row.map((value, cell) => <td key={cell}>{value}</td>)}</tr>)}
        </tbody>
      </table>
    </div>
  )
}

export function SolutionResults({ result }: { result: SolutionResult }) {
  const overview = result.solution_overview
  const processing = result.processing_design
  const mechanisms = processing.common_mechanisms
  const architecture = result.data_architecture
  const orchestration = result.orchestration_design
  const quality = result.data_quality_and_operations
  const testing = result.testing_and_acceptance
  const deployment = result.deployment_and_rollback
  const taskNames = new Map(orchestration.tasks.map((task) => [task.id, task.name]))
  return (
    <div className="modeling-results solution-results">
      <Card title="二、方案概要">
        <p><strong>业务背景</strong> {overview.background ?? '未指定'}</p>
        <strong>设计目标</strong><Notes items={overview.objectives} />
        <p><strong>整体技术实现思路</strong> {overview.solution_summary}</p>
      </Card>
      <Card title="三、技术选型">
        <SolutionTable label="技术选型" columns={['组件', '选型', '来源', '理由', '适用条件']} rows={
          result.technology_selection.map((item) => [
            item.component, item.technology, item.basis ? techBasis[item.basis] : '未标明', item.rationale, <Notes items={item.conditions} />,
          ])
        } />
      </Card>
      <Card title="四、数据架构">
        <SolutionFlow flow={architecture.flow} label="数据架构流程图" />
        {architecture.source_inputs.length > 0 && (
          <details className="model-evidence">
            <summary>源表与字段</summary>
            <ul>{architecture.source_inputs.map(({ table, fields }, index) => (
              <li key={index}><code>{[table.database_name, table.schema_name, table.name].filter(Boolean).join('.')}</code>
                {' · '}{fields.join('、')}</li>
            ))}</ul>
          </details>
        )}
        {architecture.notes.length > 0 && <Notes items={architecture.notes} />}
      </Card>
      <Card title="五、物理数据模型">
        {!result.physical_data_models.length && <p>物理模型有待确认。</p>}
        {result.physical_data_models.map((table) => (
          <section className="model-section" key={table.name}>
            <h3><code>{table.name}</code> <Tag>{table.role === 'target' ? '目标表' : '中间表'}</Tag></h3>
            <p>{table.purpose}</p>
            <SolutionTable label={`${table.name} 字段`} columns={['字段', '类型', '可空', '说明']} rows={
              table.fields.map((field) => [
                <code>{field.name}</code>, <code>{field.data_type}</code>,
                field.nullable === null ? '待确认' : field.nullable ? '是' : '否', field.description,
              ])
            } />
            <SolutionTable label={`${table.name} 物理约束`} columns={['约束', '设计']} rows={[
              ['主键', table.primary_key.join(' + ') || '未设置'],
              ['索引', table.indexes.length
                ? <Notes items={table.indexes.map((item) => `${item.name}（${item.fields.join('、')}）· ${item.purpose}`)} /> : '未设置'],
              ['分区', table.partition ? `${table.partition.fields.join('、')} · ${table.partition.strategy}` : '未设置'],
            ]} />
          </section>
        ))}
      </Card>
      <Card title="六、数据处理设计">
        <h3>核心字段计算</h3>
        <SolutionTable label="核心字段计算" columns={['目标字段', '来源', '最终采用的计算逻辑']} rows={
          processing.field_calculations.map((item) => [
            <code>{item.target_table}.{item.target_field}</code>,
            [...item.sources.map(({ table, field }) => [table.database_name, table.schema_name, table.name, field].filter(Boolean).join('.')),
              ...item.target_dependencies.map((name) => `目标字段 ${name}`)].join('、') || '—',
            item.calculation,
          ])
        } />
        <h3>处理场景</h3>
        <SolutionTable label="处理场景" columns={['场景', '状态', '设计', '条件']} rows={
          processing.scenarios.map((item) => [
            modeLabels[item.mode], <Tag>{statusLabels[item.status]}</Tag>, item.design, <Notes items={item.conditions} />,
          ])
        } />
        <h3>公共处理机制</h3>
        <SolutionTable label="公共处理机制" columns={['机制', '设计']} rows={[
          ['写入策略', mechanisms.write_strategy ?? '未指定'],
          ['事务边界', mechanisms.transaction_boundary ?? '未指定'],
          ['幂等', mechanisms.idempotency ?? '未指定'],
          ['并发控制', mechanisms.concurrency_control ?? '未指定'],
          ['失败回滚', mechanisms.failure_rollback ?? '未指定'],
          ['恢复', mechanisms.recovery ?? '未指定'],
        ]} />
      </Card>
      <Card title="七、调度设计">
        <p>总体调度：{orchestration.schedule ?? '待确认'}</p>
        <SolutionFlow flow={orchestration.flow} label="调度任务流程图" />
        <SolutionTable label="任务设计" columns={['顺序', '任务名称', '类型', '调度周期', '依赖', '参数']} rows={
          [...orchestration.tasks].sort((a, b) => a.execution_order - b.execution_order).map((task) => [
            task.execution_order, task.name, task.task_type, task.schedule ?? '待确认',
            task.dependencies.map((id) => taskNames.get(id) ?? id).join('、') || '—', <Notes items={task.parameters} />,
          ])
        } />
      </Card>
      <Card title="八、数据质量与运维">
        <SolutionTable label="数据质量与运维" columns={['项目', '设计']} rows={[
          ['数据质量', <Notes items={quality.quality_checks} />], ['对账', <Notes items={quality.reconciliation} />],
          ['监控', <Notes items={quality.monitoring} />], ['告警', <Notes items={quality.alerts} />],
          ['恢复', <Notes items={quality.recovery} />],
        ]} />
      </Card>
      <Card title="九、自测与验收">
        <SolutionTable label="测试计划" columns={['项目', '计划']} rows={[
          ['测试环境', testing.environment ?? '待确认'], ['数据准备', <Notes items={testing.data_preparation} ordered />],
          ['验收标准', <Notes items={testing.acceptance_criteria} />],
        ]} />
        <SolutionTable label="自测与验收" columns={['场景', '分类', '操作步骤', '预期结果', '实际结果']} rows={
          testing.scenarios.map((item) => [
            item.name, testLabels[item.category], <Notes items={item.steps} ordered />, item.expected_result, <Tag>待测试</Tag>,
          ])
        } />
      </Card>
      <Card title="十、部署与回滚">
        <SolutionTable label="部署与回滚" columns={['项目', '步骤']} rows={[
          ['部署前置条件', <Notes items={deployment.prerequisites} ordered />],
          ['部署步骤', <Notes items={deployment.deployment_steps} ordered />],
          ['上线验证', <Notes items={deployment.verification} ordered />],
          ['回滚', <Notes items={deployment.rollback_steps} ordered />],
        ]} />
      </Card>
      <Card title="十一、设计假设与风险">
        <SolutionTable label="设计假设与风险" columns={['编号', '待确认事项', '当前采用方案', '潜在影响', '风险等级']} rows={
          result.assumptions_and_risks.map((item) => [
            item.id, item.open_question, item.adopted_approach ?? '—', item.potential_impact,
            item.risk_level ? riskLevels[item.risk_level] : '未评定',
          ])
        } />
      </Card>
    </div>
  )
}
