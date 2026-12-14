import { Card, Tag } from 'antd'
import { EvidenceDetails } from './EvidenceDetails'
import type { ReviewRisk, Stage4Result } from './requirementsApi'

const severityLabels = { HIGH: '高风险', MEDIUM: '中风险', LOW: '低风险' } as const
const severityColors = { HIGH: 'red', MEDIUM: 'orange', LOW: 'blue' }
const severities = ['HIGH', 'MEDIUM', 'LOW'] as const
const riskTypes: Record<ReviewRisk['type'], string> = {
  REQUIREMENT_GAP: '需求缺失',
  RULE_CONFLICT: '业务规则冲突',
  DATA_FEASIBILITY: '数据可行性',
  DATA_RISK: '数据风险',
  OPEN_QUESTION: '待确认事项',
}

export function Stage4Results({ result }: { result: Stage4Result | null }) {
  if (!result) return <Card title="风险与待确认事项">暂无已保存的分析结果。</Card>
  const risks = result.risks_and_open_questions
  const blocking = risks.filter((risk) => risk.blocks_design).length

  return (
    <Card title="风险与待确认事项">
      <div className="analysis-run" aria-label="风险统计">
        <Tag>问题总数 {risks.length}</Tag>
        {severities.map((severity) => (
          <Tag key={severity} color={severityColors[severity]}>
            {severityLabels[severity]} {risks.filter((risk) => risk.severity === severity).length}
          </Tag>
        ))}
        <Tag color={blocking ? 'red' : undefined}>阻塞技术设计 {blocking}</Tag>
      </div>
      {!risks.length ? (
        <p className="review-empty">未发现风险或待确认事项。</p>
      ) : (
        <div className="source-table-scroll model-table-scroll review-table">
          <table aria-label="风险与待确认事项">
            <thead>
              <tr><th>问题与类型</th><th>风险与阻塞</th><th>涉及对象</th><th>问题及影响</th><th>建议处理与依据</th></tr>
            </thead>
            <tbody>
              {risks.map((risk, index) => (
                <tr key={index}>
                  <td><strong>{risk.title}</strong><div className="model-origin">{riskTypes[risk.type]}</div></td>
                  <td>
                    <Tag color={severityColors[risk.severity]}>{severityLabels[risk.severity]}</Tag>
                    <div className={`model-origin${risk.blocks_design ? ' stage-basis-pending' : ''}`}>
                      {risk.blocks_design ? '阻塞技术设计' : '不阻塞技术设计'}
                    </div>
                  </td>
                  <td>{risk.affected_objects.join('、')}</td>
                  <td>{risk.description}<div className="review-impact"><strong>可能影响</strong> {risk.impact}</div></td>
                  <td>{risk.recommendation}<EvidenceDetails items={risk.evidence} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}
