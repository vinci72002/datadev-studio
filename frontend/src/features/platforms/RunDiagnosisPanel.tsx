import { Alert, Button, Card, Collapse, Descriptions, Empty, Select, Space, Spin, Table, Tag } from 'antd'
import { useEffect, useState } from 'react'
import { platformRequest } from './platformApi'

type Patch = { kind: 'code' | 'config'; field: string; before: unknown; after: unknown; diff?: string[] }
type Context = {
  workflow?: { version?: number }; task?: { version?: string }; dolphinscheduler_version?: string; current_task_version?: string; task_execution?: { state?: string; verified: boolean }
}
type Result = {
  diagnosis: { status?: 'NO_FAULT' | 'FAULT_CONFIRMED' | 'SUSPECTED_FAULT' | 'INSUFFICIENT_EVIDENCE' | null
    summary?: string; root_cause?: string | null; evidence: number[]; fault_category?: string; confidence?: string }
  repair: { changes: Patch[]; conditions?: string[]; manual_steps: { operation_path: string; field: string; value: string | null; action: string; prerequisite?: string | null }[] }
  verification: { operation: string; expected_result: string }[]
}
type Diagnosis = {
  id: string; log_hash?: string; status: 'running' | 'succeeded' | 'failed'; model: string; created_at: string
  input_tokens?: number; output_tokens?: number; duration_ms?: number; error?: string; result?: Result; context?: Context
}
const status = { running: '分析中', succeeded: '分析成功', failed: '分析失败' }

export function RunDiagnosisPanel({ endpoint, complete, onEvidence }: {
  endpoint: string; complete: boolean; onEvidence: (line: number, hash?: string) => void
}) {
  const [history, setHistory] = useState<Diagnosis[]>()
  const [selected, setSelected] = useState<string>()
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const pending = history?.some((item) => item.status === 'running')

  useEffect(() => {
    let active = true
    let timer: number | undefined
    async function load() {
      try {
        const rows = await platformRequest<Diagnosis[]>(endpoint + '?view=3')
        if (!active) return
        setHistory(rows)
        if (rows.some((item) => item.status === 'running')) timer = window.setTimeout(() => void load(), 3000)
      } catch (failure) {
        if (active) setError((failure as Error).message)
      }
    }
    void load()
    return () => { active = false; window.clearTimeout(timer) }
  }, [endpoint, pending])

  async function diagnose() {
    if (!complete || !history || running || pending) return
    setError('')
    setRunning(true)
    try {
      const { confirmation } = await platformRequest<{ confirmation: string }>(endpoint + '/estimate', 'POST')
      const result = await platformRequest<Diagnosis>(endpoint + '?view=3', 'POST', {
        confirmation, request_id: crypto.randomUUID(), rerun: history.length > 0,
      })
      setSelected(result.id)
      setHistory((current) => [result, ...(current ?? []).filter((item) => item.id !== result.id)])
      if (result.status === 'running') {
        const rows = await platformRequest<Diagnosis[]>(endpoint + '?view=3')
        setHistory(rows)
      }
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setRunning(false)
    }
  }

  const current = history?.find((item) => item.id === selected) ?? history?.[0]
  const result = current?.result
  return <Space direction="vertical" size="middle" className="workflow-run-dialog">
    <Space wrap>
      <Button type="primary" loading={running || pending} disabled={!complete || !history || running || pending}
        onClick={() => void diagnose()}>{history?.length ? '重新分析' : '开始 AI 诊断'}</Button>
      {current && <Tag color={current.status === 'failed' ? 'error' : current.status === 'succeeded' ? 'success' : 'processing'}>
        {status[current.status]}
      </Tag>}
      {(running || pending) && <span>正在分析完整日志…</span>}
      {history && history.length > 0 && <Select aria-label="历史诊断" style={{ minWidth: 230 }}
        value={current?.id} onChange={setSelected} options={history.map((item) => ({
          value: item.id, label: `${new Date(item.created_at).toLocaleString()} · ${status[item.status]}`,
        }))} />}
    </Space>
    {!complete && <Alert type="info" message="完整日志保存后可开始诊断。请在「运行日志」中同步。" />}
    {(error || current?.error) && <Alert type="error" showIcon message={error || current?.error} />}
    {!history && !error && <Spin />}
    {!current && !running && history && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无诊断记录" />}
    {current && <span className="workflow-run-meta">
      {current.model} · 输入 {current.input_tokens ?? '—'} Token · 输出 {current.output_tokens ?? '—'} Token
      {current.duration_ms != null && ` · ${(current.duration_ms / 1000).toFixed(2)} 秒`}
    </span>}
    {result && <DiagnosisSections result={result} context={current?.context} onEvidence={(line) => onEvidence(line, current?.log_hash)} />}
  </Space>
}

const outcomes = { NO_FAULT: '运行正常', FAULT_CONFIRMED: '已确认故障', SUSPECTED_FAULT: '疑似异常', INSUFFICIENT_EVIDENCE: '证据不足' }
const levels: Record<string, string> = { LOW: '低', MEDIUM: '中', HIGH: '高' }
const displayValue = (value: unknown) => typeof value === 'string' ? value : JSON.stringify(value)

const categories: Record<string, string> = {
  NONE: '正常运行', SQL_PARAMETER: 'SQL 参数', SQL_EXECUTION: 'SQL 执行', CONFIGURATION: '任务配置',
  PERMISSION: '权限', INFRASTRUCTURE: '基础设施', DATA_QUALITY: '数据质量', UNKNOWN: '未确定',
}

function DiagnosisSections({ result, context, onEvidence }: {
  result: Result; context?: Context; onEvidence: (line: number) => void
}) {
  const { diagnosis, repair, verification } = result
  const normal = diagnosis.status === 'NO_FAULT'
  const config = repair.changes.filter((change) => change.kind === 'config')
  const code = repair.changes.filter((change) => change.kind === 'code')
  return <Space direction="vertical" size="middle" className="workflow-run-dialog">
    <Card size="small" title="故障诊断">
      {normal && <Alert type="success" showIcon message="运行正常，无需修复" />}
      <Descriptions column={1} size="small" items={[
        ...(!normal && diagnosis.status ? [{ label: '诊断结论', children: outcomes[diagnosis.status] }] : []),
        ...(context?.task_execution?.verified ? [{ label: '海豚执行状态', children: context.task_execution.state }] : []),
        { label: '结论概要', children: diagnosis.summary },
        ...(!normal ? [
          { label: '故障分类', children: diagnosis.fault_category ? categories[diagnosis.fault_category] ?? diagnosis.fault_category : '—' },
          { label: '根本原因', children: diagnosis.root_cause ?? '待核实' },
        ] : []),
        { label: '诊断置信程度', children: diagnosis.confidence ? levels[diagnosis.confidence] : '—' },
        ...(context ? [{ label: '版本依据', children:
          `DolphinScheduler ${context.dolphinscheduler_version ?? '未知'} · 工作流版本 ${context.workflow?.version ?? '未知'} · 故障任务版本 ${context.task?.version ?? '未知'} · 当前任务版本 ${context.current_task_version ?? '未知'}` }] : []),
        { label: '日志证据', children: diagnosis.evidence.length ? <Space wrap>
          {diagnosis.evidence.map((line) => <Button type="link" size="small" key={line}
            onClick={() => onEvidence(line)}>第{line}行</Button>)}
        </Space> : '暂无可引用的日志行' },
      ]} />
    </Card>
    {(repair.changes.length > 0 || repair.manual_steps.length > 0) && <Card size="small" title="修复方案">
      {config.length > 0 && <Table size="small" pagination={false} scroll={{ x: 430 }}
        rowKey="index" dataSource={config.map((patch, index) => ({ ...patch, index }))} columns={[
          { title: '配置字段', dataIndex: 'field' },
          { title: '修改前', dataIndex: 'before', render: (value: unknown) => <code>{displayValue(value)}</code> },
          { title: '修改后', dataIndex: 'after', render: (value: unknown) => <code>{displayValue(value)}</code> },
        ]} />}
      {code.map((patch, index) => <div key={index}>
        <strong>{patch.field}</strong>
        <pre className="diagnosis-code-diff">{patch.diff?.map((line, lineIndex) =>
          <span key={lineIndex} className={line.startsWith('+') ? 'added' : line.startsWith('-') ? 'removed' : undefined}>{line}{'\n'}</span>)}</pre>
      </div>)}
      {repair.manual_steps.length > 0 && <Table
        dataSource={repair.manual_steps.map((step, index) => ({ ...step, index }))} rowKey="index"
        size="small" pagination={false} scroll={{ x: 500 }} columns={[
          { title: '操作路径', dataIndex: 'operation_path' }, { title: '字段', dataIndex: 'field' },
          { title: '值', dataIndex: 'value', render: (value: string | null) => value ?? '待确认' },
          { title: '人工操作', dataIndex: 'action' }, { title: '前置条件', dataIndex: 'prerequisite' },
        ]} />}
      {!!repair.conditions?.length && <Alert type="warning" showIcon message="修改前需确认"
        description={<ul>{repair.conditions.map((condition) => <li key={condition}>{condition}</li>)}</ul>} />}
    </Card>}
    {verification.length > 0 && <Collapse size="small" items={[
      { key: 'verification', label: '修复验证', children:
        <Table size="small" pagination={false} rowKey="index"
          dataSource={verification.map((item, index) => ({ ...item, index }))} columns={[
            { title: '验证操作', dataIndex: 'operation' }, { title: '预期结果', dataIndex: 'expected_result' },
          ]} /> },
    ]} />}
  </Space>
}
