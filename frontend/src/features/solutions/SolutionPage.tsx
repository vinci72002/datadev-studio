import { DownloadOutlined } from '@ant-design/icons'
import { Alert, Button, Card, Dropdown, Form, Input, Space, Spin, Tag } from 'antd'
import { useEffect, useState } from 'react'
import { SolutionBasics } from './SolutionBasics'
import { SolutionResults } from './SolutionResults'
import { solutionRequest } from './solutionApi'
import type { Engines, Parameters, SolutionView } from './solutionApi'

const emptyParameters: Parameters = { compute_engine: null, target_storage: null, scheduler: null, constraints: null }
const statusLabels = { running: '生成中', succeeded: '生成成功', failed: '生成失败' }

export function SolutionPage({ id }: { id: string }) {
  const [view, setView] = useState<SolutionView>()
  const [draft, setDraft] = useState<Parameters>(emptyParameters)
  const [action, setAction] = useState<'save' | 'generate'>()
  const [error, setError] = useState('')
  const status = view?.run?.status
  const generating = action === 'generate' || status === 'running'
  const locked = generating || action === 'save'
  const dirty = Boolean(view && (Object.keys(draft) as (keyof Parameters)[]).some(
    (key) => (draft[key]?.trim() || null) !== view.parameters[key],
  ))

  useEffect(() => {
    const controller = new AbortController()
    void solutionRequest(id, 'read', undefined, controller.signal)
      .then((latest) => {
        if (controller.signal.aborted) return
        setView(latest)
        setDraft(latest.parameters)
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure.message)
      })
    return () => controller.abort()
  }, [id])

  useEffect(() => {
    if (action || status !== 'running') return
    const controller = new AbortController()
    let timer: number | undefined
    async function refresh() {
      try {
        const latest = await solutionRequest(id, 'read', undefined, controller.signal)
        if (controller.signal.aborted) return
        setView(latest)
        if (latest.run?.status === 'running') timer = window.setTimeout(() => void refresh(), 2500)
      } catch (failure) {
        if (!controller.signal.aborted) setError((failure as Error).message)
      }
    }
    timer = window.setTimeout(() => void refresh(), 2500)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [id, action, status])

  async function submit(next: 'save' | 'generate') {
    setAction(next)
    setError('')
    try {
      const latest = await solutionRequest(id, next, draft)
      setView(latest)
      setDraft(latest.parameters)
    } catch (failure) {
      setError((failure as Error).message)
      const latest = await solutionRequest(id, 'read').catch(() => undefined)
      if (latest) setView(latest)
    } finally {
      setAction(undefined)
    }
  }

  function update(field: keyof Parameters, value: string) {
    setDraft((current) => ({ ...current, [field]: value }))
  }

  return (
    <>
      <div className="projects-heading">
        <h1>技术方案</h1>
        <Dropdown trigger={['click']} menu={{ items: [
          { key: 'docx', label: <a href={`/api/projects/${encodeURIComponent(id)}/solution/export/docx`}>Word（.docx）</a> },
          { key: 'pdf', label: <a href={`/api/projects/${encodeURIComponent(id)}/solution/export/pdf`}>PDF（.pdf）</a> },
          { key: 'md', label: <a href={`/api/projects/${encodeURIComponent(id)}/solution/export/md`}>Markdown（.md）</a> },
        ] }} disabled={!view?.result}>
          <Button icon={<DownloadOutlined />} disabled={!view?.result}>导出文档</Button>
        </Dropdown>
      </div>
      <div className="analysis-panel">
        {error && <Alert type="error" showIcon message={error} />}
        {!view && !error && <Spin aria-label="正在加载技术方案" />}
        {view && !view.configured && <Alert showIcon type="info" message="配置 DeepSeek API Key 后可生成方案。" />}
        {view && !view.analyses_ready && (
          <Alert showIcon type="info" message={
            <span>请先完成有效的四阶段<a href={`/projects/${id}/analysis`}>需求分析</a>。待确认事项可带入方案。</span>
          } />
        )}
        <Card title="技术参数">
          <Form layout="vertical" disabled={!view || locked}>
            <div className="solution-parameters">
              <Form.Item label="计算引擎" htmlFor="solution-compute">
                <Input id="solution-compute" maxLength={200} placeholder="由 AI 推荐" value={draft.compute_engine ?? ''}
                  onChange={(event) => update('compute_engine', event.target.value)} />
              </Form.Item>
              <Form.Item label="目标存储" htmlFor="solution-storage">
                <Input id="solution-storage" maxLength={200} placeholder="由 AI 推荐" value={draft.target_storage ?? ''}
                  onChange={(event) => update('target_storage', event.target.value)} />
              </Form.Item>
              <Form.Item label="调度平台" htmlFor="solution-scheduler">
                <Input id="solution-scheduler" maxLength={200} placeholder="由 AI 推荐" value={draft.scheduler ?? ''}
                  onChange={(event) => update('scheduler', event.target.value)} />
              </Form.Item>
            </div>
            <Form.Item label="其他技术约束" htmlFor="solution-constraints">
              <Input.TextArea id="solution-constraints" rows={3} maxLength={2000} placeholder="选填，例如版本限制或部署环境"
                value={draft.constraints ?? ''} onChange={(event) => update('constraints', event.target.value)} />
            </Form.Item>
            <Space wrap>
              <Button disabled={!dirty || locked} loading={action === 'save'} onClick={() => void submit('save')}>
                保存参数
              </Button>
              <Button type="primary" disabled={!view?.configured || !view.analyses_ready || locked}
                loading={generating} onClick={() => void submit('generate')}>
                {view?.result ? '重新生成' : '生成方案'}
              </Button>
            </Space>
          </Form>
          <p className="source-hint">点击生成会将项目资料、相关分析参考和技术参数发送给 DeepSeek。</p>
        </Card>
        {(view?.run || generating) && (
          <div className="analysis-run" aria-live="polite">
            <Tag color={generating ? 'blue' : status === 'succeeded' ? 'green' : 'error'}>
              {generating ? '生成中' : status && statusLabels[status]}
            </Tag>
            {!generating && view?.run && (
              <span>
                {view.run.model} · 输入 {view.run.input_tokens ?? '—'} Token · 输出 {view.run.output_tokens ?? '—'} Token
                {view.run.duration_ms !== null && ` · ${(view.run.duration_ms / 1000).toFixed(2)} 秒`}
              </span>
            )}
          </div>
        )}
        {!generating && view?.run?.error && <Alert showIcon type="error" message={view.run.error} />}
        {view?.legacy && <Alert showIcon type="info" message="这是旧版方案。重新生成可补充新增章节。" />}
        {view?.stale && <Alert showIcon type="warning" message="需求、分析结果或技术参数已更新，当前方案已失效。" />}
        {view?.result && dirty && !view.stale && <Alert showIcon type="info" message="技术参数有未保存的更改，当前方案仍基于已保存参数。" />}
        {view?.result_model && <p className="analysis-note">方案模型 · {view.result_model}</p>}
        {view && <SolutionBasics id={id} document={view.document} disabled={locked}
          onSaved={(latest, engines) => {
            setView(latest)
            setDraft((current) => {
              const updated = { ...current }
              for (const key of Object.keys(engines) as (keyof Engines)[]) {
                updated[key] = latest.parameters[key]
              }
              return updated
            })
          }} />}
        {view?.result && <SolutionResults result={view.result} />}
        {view && !view.result && !generating && <Card title="技术方案结果">暂无已保存的技术方案。</Card>}
      </div>
    </>
  )
}
