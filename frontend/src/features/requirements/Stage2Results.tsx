import { Card } from 'antd'
import { EvidenceDetails } from './EvidenceDetails'
import type { Stage2Result } from './requirementsApi'

const ruleLabels = { filter: '数据过滤', join: '数据关联', grouping: '数据聚合', other: '其他规则' }

function Origin({ value, specified }: { value: unknown; specified: boolean }) {
  if (value === null) return <small className="model-origin">待确认</small>
  return <small className={`model-origin${specified ? ' specified' : ''}`}>
    {specified ? '需求明确' : 'AI 建议'}
  </small>
}

function Questions({ items }: { items: string[] }) {
  if (!items.length) return null
  return (
    <div className="model-questions">
      <h4>待确认事项</h4>
      <ol>{items.map((item, index) => <li key={index}>{item}</li>)}</ol>
    </div>
  )
}

export function Stage2Results({ result }: { result: Stage2Result | null }) {
  if (!result) {
    return (
      <div className="modeling-results">
        <Card title="目标数据模型">暂无已保存的分析结果。</Card>
        <Card title="字段映射与计算规则">暂无已保存的分析结果。</Card>
      </div>
    )
  }

  const mapping = result.mapping_and_calculation
  return (
    <div className="modeling-results">
      <Card title="目标数据模型">
        {!result.target_data_models.length && <p>目标表待确认。</p>}
        {result.target_data_models.map((table) => (
          <section className="model-section" key={table.name}>
            <div className="model-overview">
              <h3><code>{table.name}</code> <Origin value={table.name} specified={table.specified.includes('name')} /></h3>
              <dl>
                <div>
                  <dt>业务用途</dt>
                  <dd>{table.purpose ?? '—'} <Origin value={table.purpose} specified={table.specified.includes('purpose')} /></dd>
                </div>
                <div>
                  <dt>数据粒度</dt>
                  <dd>{table.grain ?? '—'} <Origin value={table.grain} specified={table.specified.includes('grain')} /></dd>
                </div>
                <div>
                  <dt>业务唯一键</dt>
                  <dd><code>{table.unique_key?.join(' + ') ?? '—'}</code> <Origin value={table.unique_key} specified={table.specified.includes('unique_key')} /></dd>
                </div>
                <div><dt>字段数量</dt><dd>{table.fields.length}</dd></div>
              </dl>
              <EvidenceDetails items={table.evidence} />
            </div>
            <div className="source-table-scroll model-table-scroll">
              <table aria-label={`${table.name} 目标字段`}>
                <thead><tr><th>字段名称</th><th>建议类型</th><th>可空</th><th>业务含义</th></tr></thead>
                <tbody>
                  {table.fields.map((field) => (
                    <tr key={field.name}>
                      <td><code>{field.name}</code> <Origin value={field.name} specified={field.specified.includes('name')} /></td>
                      <td><code>{field.data_type ?? '—'}</code> <Origin value={field.data_type} specified={field.specified.includes('data_type')} /></td>
                      <td>{field.nullable === null ? '—' : field.nullable ? '是' : '否'} <Origin value={field.nullable} specified={field.specified.includes('nullable')} /></td>
                      <td>{field.meaning ?? '—'} <Origin value={field.meaning} specified={field.specified.includes('meaning')} /> <EvidenceDetails items={field.evidence} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        ))}
      </Card>

      <Card title="字段映射与计算规则">
        {mapping.tables.map((table) => (
          <section className="model-section" key={table.target_table}>
            <h3>目标表 <code>{table.target_table}</code></h3>
            <h4>表级计算规则</h4>
            {table.table_rules.length ? (
              <div className="source-table-scroll model-table-scroll">
                <table aria-label={`${table.target_table} 表级计算规则`}>
                  <thead><tr><th>规则类型</th><th>计算逻辑</th></tr></thead>
                  <tbody>
                    {table.table_rules.map((rule, index) => (
                      <tr key={index}>
                        <td>{ruleLabels[rule.kind]}</td>
                        <td>{rule.logic} <EvidenceDetails items={rule.evidence} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p>暂无已明确的表级规则。</p>}
            <h4>字段级映射</h4>
            <div className="source-table-scroll model-table-scroll">
              <table aria-label={`${table.target_table} 字段级映射`}>
                <thead><tr><th>目标字段</th><th>源字段或目标依赖</th><th>映射类型</th><th>计算逻辑</th></tr></thead>
                <tbody>
                  {table.field_mappings.map((item) => {
                    const sources = item.source_fields.map(({ table: ref, field }) =>
                      [ref.database_name, ref.schema_name, ref.name, field].filter(Boolean).join('.'),
                    )
                    const inputs = [...sources, ...item.target_dependencies.map((field) => `目标字段 ${field}`)]
                    return (
                      <tr key={item.target_field}>
                        <td><code>{item.target_field}</code></td>
                        <td><code>{inputs.join(', ') || '—'}</code></td>
                        <td>{item.mapping_type ?? '待确认'}</td>
                        <td>
                          {item.calculation ?? '—'}
                          {item.open_question && <div className="model-origin">待确认：{item.open_question}</div>}
                          <EvidenceDetails items={item.evidence} />
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <Questions items={table.open_questions} />
          </section>
        ))}
        <Questions items={mapping.open_questions} />
      </Card>
    </div>
  )
}
