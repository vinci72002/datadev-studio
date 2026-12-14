import { Card } from 'antd'
import { EvidenceDetails } from './EvidenceDetails'
import type { Basis, NonFunctionalCategory, Stage3Result } from './requirementsApi'

const basisLabels: Record<Basis | 'unspecified', string> = {
  explicit: '需求明确', suggestion: 'AI 建议', pending: '待确认', unspecified: '未指定',
}
const checkLabels = {
  completeness: '完整性', uniqueness: '唯一性', accuracy: '准确性',
  consistency: '一致性', anomaly: '业务异常', idempotency: '幂等性',
}
const categoryLabels: Record<NonFunctionalCategory, string> = {
  performance: '处理性能', freshness: '数据时效性', volume_scalability: '数据量及扩展性',
  reliability: '可靠性与恢复', security: '安全与权限', retention: '数据保留',
  monitoring: '监控与告警', cost: '资源与成本',
}

function BasisLabel({ basis }: { basis: Basis | 'unspecified' }) {
  return <span className={`model-origin stage-basis stage-basis-${basis}`}>{basisLabels[basis]}</span>
}

export function Stage3Results({ result }: { result: Stage3Result | null }) {
  if (!result) {
    return (
      <div className="modeling-results">
        <Card title="数据处理与调度">暂无已保存的分析结果。</Card>
        <Card title="数据质量与验收">暂无已保存的分析结果。</Card>
        <Card title="非功能性需求">暂无已保存的分析结果。</Card>
      </div>
    )
  }

  return (
    <div className="modeling-results">
      <Card title="数据处理与调度">
        <div className="source-table-scroll model-table-scroll">
          <table aria-label="数据处理与调度">
            <thead><tr><th>分析项目</th><th>处理要求</th><th>依据</th></tr></thead>
            <tbody>
              {result.data_processing.map((item, index) => (
                <tr key={index}>
                  <td><strong>{item.item}</strong></td>
                  <td>{item.requirement} <EvidenceDetails items={item.evidence} /></td>
                  <td><BasisLabel basis={item.basis} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="数据质量与验收">
        <div className="source-table-scroll model-table-scroll">
          <table aria-label="统一数据质量与验收清单">
            <thead><tr><th>检查项目</th><th>类型</th><th>检查对象</th><th>检查规则</th><th>预期结果</th><th>依据</th></tr></thead>
            <tbody>
              {result.quality_and_acceptance.map((item, index) => (
                <tr key={index}>
                  <td><strong>{item.name}</strong></td>
                  <td>{checkLabels[item.check_type]}</td>
                  <td>{item.check_object}</td>
                  <td>{item.rule} <EvidenceDetails items={item.evidence} /></td>
                  <td>{item.expected_result}</td>
                  <td><BasisLabel basis={item.basis} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="非功能性需求">
        <div className="source-table-scroll model-table-scroll">
          <table aria-label="非功能性需求">
            <thead><tr><th>分类</th><th>要求</th><th>依据</th></tr></thead>
            <tbody>
              {result.non_functional_requirements.map((item, index) => (
                <tr key={index}>
                  <td>{categoryLabels[item.category]}</td>
                  <td>{item.requirement ?? '—'} <EvidenceDetails items={item.evidence} /></td>
                  <td><BasisLabel basis={item.basis} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
