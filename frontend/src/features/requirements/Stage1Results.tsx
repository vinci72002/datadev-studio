import { Card, Tag } from 'antd'
import type { Evidence, Stage1Result, TableRef } from './requirementsApi'

function tableName(ref: TableRef) {
  return [ref.database_name, ref.schema_name, ref.name].filter(Boolean).join('.')
}

function TextItems({ label, items }: { label: string; items: string[] }) {
  return (
    <div className="analysis-detail">
      <h4>{label}</h4>
      {items.length ? <ul>{items.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p>—</p>}
    </div>
  )
}

function EvidenceList({ items }: { items: Evidence[] }) {
  return (
    <div className="analysis-detail">
      <h4>原文依据</h4>
      {items.map((item, index) => (
        <blockquote key={index}>{item.excerpt}<cite>{item.source === 'document' ? '需求文档' : '原始 DDL'}</cite></blockquote>
      ))}
    </div>
  )
}

export function Stage1Results({ result }: { result: Stage1Result | null }) {
  const overview = result?.business_overview
  const sources = result?.data_sources
  return (
    <div className="analysis-modules">
      <Card title="业务概要">
        {overview ? (
          <>
            <TextItems label="业务背景" items={overview.background ? [overview.background] : []} />
            <TextItems label="业务目标" items={overview.objectives} />
            <TextItems label="包含范围" items={overview.in_scope} />
            <TextItems label="排除范围" items={overview.out_of_scope} />
            <TextItems label="统计粒度" items={overview.grain ? [overview.grain] : []} />
            <TextItems label="推断与假设" items={overview.assumptions} />
            <TextItems label="待确认事项" items={overview.open_questions} />
            <EvidenceList items={overview.evidence} />
          </>
        ) : <p>暂无已保存的分析结果。</p>}
      </Card>
      <Card title="数据来源与关联">
        {sources ? (
          <>
            <h4>源表</h4>
            {sources.tables.length === 0 && <p>—</p>}
            {sources.tables.map((item, index) => (
              <div className="analysis-source" key={index}>
                <strong><code>{tableName(item.table)}</code></strong>
                {item.purpose && <p>{item.purpose}</p>}
                <p>字段：<code>{item.fields.join(', ') || '—'}</code></p>
                <p>主键：<code>{item.primary_key.join(', ') || '—'}</code></p>
                <EvidenceList items={item.evidence} />
              </div>
            ))}
            <h4>关联关系</h4>
            {sources.relationships.length === 0 && <p>—</p>}
            {sources.relationships.map((item, index) => (
              <div className="analysis-source" key={index}>
                <Tag color={item.basis === 'fact' ? 'green' : 'orange'}>{item.basis === 'fact' ? '事实' : '推断'}</Tag>
                <strong><code>{tableName(item.left_table)} → {tableName(item.right_table)}</code></strong>
                <p>{item.explanation}</p>
                <p>关联字段：<code>{item.column_pairs.map(({ left_field, right_field }) => `${left_field} = ${right_field}`).join(', ')}</code></p>
                <p>关联基数：{item.cardinality ?? '待确认'}</p>
                <EvidenceList items={item.evidence} />
              </div>
            ))}
            <TextItems label="数据依赖" items={sources.dependencies} />
            <TextItems label="推断与假设" items={sources.assumptions} />
            <TextItems label="待确认事项" items={sources.open_questions} />
          </>
        ) : <p>暂无已保存的分析结果。</p>}
      </Card>
    </div>
  )
}
