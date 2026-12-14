import { Alert, Button, Card, Input, Modal, Space, Spin, Tag, message } from 'antd'
import { useEffect, useState } from 'react'
import { CodeFiles } from './CodeFiles'
import { codeRequest, codeUrl } from './codeApi'
import type { CodeView } from './codeApi'

const runLabels = { running: '生成中', succeeded: '生成成功', failed: '生成失败' }
const riskLabels = { high: '高', medium: '中', low: '低' }

export function CodePage({ id }: { id: string }) {
  const [view, setView] = useState<CodeView>()
  const [selected, setSelected] = useState('')
  const [draft, setDraft] = useState<string | null>(null)
  const [decisions, setDecisions] = useState<string | null>(null)
  const [showDelivery, setShowDelivery] = useState(false)
  const [action, setAction] = useState<'generate' | 'save'>()
  const [error, setError] = useState('')
  const [notifications, holder] = message.useMessage()
  const status = view?.run?.status
  const generating = action === 'generate' || status === 'running'
  const locked = generating || action === 'save'
  const candidate = view?.candidate
  const readingDelivery = Boolean(candidate && showDelivery && view?.result)
  const visibleResult = readingDelivery ? view?.result : candidate?.result ?? view?.result
  const revision = candidate?.revision ?? view?.revision
  const findings = candidate && !readingDelivery ? view?.candidate_findings : view?.review_findings
  const files = visibleResult?.files
  const file = files?.find((item) => item.path === selected) ?? files?.find((item) => item.path === 'README.md') ?? files?.[0]
  const dirty = draft !== null && draft !== file?.content
  const endpoint = codeUrl(id)

  useEffect(() => {
    const controller = new AbortController()
    void codeRequest(id, 'read', undefined, controller.signal).then(setView).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure.message)
    })
    return () => controller.abort()
  }, [id])

  useEffect(() => {
    if (action || status !== 'running') return
    const controller = new AbortController()
    let timer: number
    async function refresh() {
      try {
        const latest = await codeRequest(id, 'read', undefined, controller.signal)
        if (controller.signal.aborted) return
        setView(latest)
        if (latest.run?.status === 'running') timer = window.setTimeout(() => void refresh(), 2000)
      } catch (failure) {
        if (!controller.signal.aborted) setError((failure as Error).message)
      }
    }
    timer = window.setTimeout(() => void refresh(), 2000)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [id, action, status])

  useEffect(() => {
    if (!dirty) return
    function beforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', beforeUnload)
    return () => window.removeEventListener('beforeunload', beforeUnload)
  }, [dirty])

  async function generate() {
    setAction('generate')
    setError('')
    try {
      const latest = await codeRequest(id, 'generate', {
        overwrite_edits: Boolean(view?.edited || candidate?.edited), expected_revision: revision ?? null,
        ...(decisions !== null && { confirmed_decisions: decisions.split('\n').map((item) => item.trim()).filter(Boolean) }),
      })
      setView(latest)
      setDecisions(null)
      setShowDelivery(false)
      setDraft(null)
      setSelected('')
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setAction(undefined)
    }
  }

  function requestGeneration() {
    if (dirty || view?.edited || candidate?.edited) {
      Modal.confirm({
        title: '重新生成代码？',
        content: '当前有效代码将保留，直到新版本通过静态审查。未保存的编辑会丢失。',
        okText: '确认重新生成', cancelText: '取消', onOk: generate,
      })
    } else {
      void generate()
    }
  }

  async function save() {
    if (!file || (draft === null && !candidate) || !revision) return
    setAction('save')
    setError('')
    try {
      setView(await codeRequest(id, 'save', { path: file.path, content: draft ?? file.content, expected_revision: revision }))
      setDraft(null)
      void notifications.success('文件已保存')
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setAction(undefined)
    }
  }

  function select(path: string) {
    if (locked || path === file?.path) return
    const switchFile = () => { setDraft(null); setSelected(path) }
    if (dirty) {
      Modal.confirm({
        title: '切换文件？', content: '当前文件有未保存的修改。',
        okText: '放弃修改并切换', cancelText: '取消', onOk: switchFile,
      })
    } else {
      switchFile()
    }
  }

  async function copy() {
    if (!file) return
    try {
      await navigator.clipboard.writeText(draft ?? file.content)
      void notifications.success('代码已复制')
    } catch {
      void notifications.error('复制失败，请手动选择代码复制。')
    }
  }

  return (
    <>
      {holder}
      <div className="projects-heading">
        <h1>代码生成</h1>
        <Button href={view?.result ? endpoint + '/download/zip' : undefined} disabled={!view?.result}>
          下载有效版本 ZIP
        </Button>
      </div>
      <div className="analysis-panel">
        {error && <Alert type="error" showIcon message={error} />}
        {!view && !error && <Spin aria-label="正在加载代码生成页面" />}
        {view && !view.configured && <Alert type="info" showIcon message="配置 DeepSeek API Key 后可生成代码。" />}
        {view && !view.solution_ready && (
          <Alert type="info" showIcon message={<span>请先生成有效的<a href={`/projects/${id}/solution`}>技术方案</a>。</span>} />
        )}
        {view?.stale && <Alert type="warning" showIcon message="需求、元数据或技术方案已更新，当前代码基于旧输入。" />}
        {view && <details>
          <summary>人工确认决定</summary>
          <Input.TextArea aria-label="人工确认决定" rows={3} disabled={locked}
            value={decisions ?? view.confirmed_decisions.join('\n')}
            placeholder="每行一项，填写已确认的规则、适用范围及依据。生成时保存。"
            onChange={(event) => setDecisions(event.target.value)} />
        </details>}
        <Space wrap>
          <Button type="primary" disabled={!view?.configured || !view.solution_ready || locked}
            loading={generating} onClick={requestGeneration}>{view?.result ? '重新生成代码' : '生成代码'}</Button>
          {candidate && view?.result && <Button disabled={locked || dirty} onClick={() => {
            setDraft(null)
            setSelected('')
            setShowDelivery(!readingDelivery)
          }}>{readingDelivery ? '查看候选版本' : '查看有效版本'}</Button>}
          {candidate && !readingDelivery && <Button disabled={locked || view?.candidate_stale || !file}
            onClick={() => void save()}>重新校验候选</Button>}
          {(view?.edited || candidate?.edited) && <Tag>含人工修改</Tag>}
        </Space>
        {(view?.run || generating) && (
          <div className="analysis-run" aria-live="polite">
            <Tag color={generating ? 'blue' : status === 'succeeded' ? 'green' : 'error'}>
              {generating ? runLabels.running : status && runLabels[status]}
            </Tag>
            {!generating && view?.run && <span>
              {view.run.model} · 输入 {view.run.input_tokens ?? '—'} Token · 输出 {view.run.output_tokens ?? '—'} Token
              {view.run.duration_ms !== null && ` · ${(view.run.duration_ms / 1000).toFixed(2)} 秒`}
            </span>}
          </div>
        )}
        {!generating && view?.run?.error && <Alert showIcon type="error"
          message={<div style={{ whiteSpace: 'pre-line' }}>{view.run.error}</div>} />}
        {candidate && !readingDelivery && <Alert showIcon type="warning" message={view?.candidate_stale
          ? '候选代码的输入已更新，请重新生成。'
          : '当前展示候选代码。保存修改时将重新审查，通过后替换有效版本。'} />}
        {files && file && (
          <Card title={`代码文件（${files.length}）`}>
            <CodeFiles key={readingDelivery ? view?.revision : revision} files={files} file={file} draft={draft} onEdit={setDraft}
              locked={locked || readingDelivery || Boolean(view?.candidate_stale)} saving={action === 'save'}
              download={candidate && !readingDelivery ? undefined : endpoint + '/download/file?' + new URLSearchParams({ path: file.path })}
              onSelect={select} onSave={() => void save()} onCopy={() => void copy()} />
          </Card>
        )}
        {visibleResult && <Card title="Job 与 DQ 静态审查">
          {findings?.some((finding) => finding.blocking)
            ? <Alert type="warning" showIcon message="存在阻塞问题，请修订后再提交部署审核。" />
            : <Alert type="info" showIcon message="静态检查未发现阻塞错误。实际执行结果以目标环境测试为准。" />}
          {!!findings?.length && <ul>{findings?.map((finding, index) =>
            <li key={index}><strong>{finding.path}{finding.line ? `:${finding.line}` : ''} · {finding.rule}</strong> — {finding.suggestion}</li>
          )}</ul>}
        </Card>}
        {visibleResult?.implementation_notes.length ? (
          <Card title="实施说明"><ul>{visibleResult.implementation_notes.map((note, index) => <li key={index}>{note}</li>)}</ul></Card>
        ) : null}
        {visibleResult && <Card title="未解决问题">
          {visibleResult.unresolved_issues.length
            ? <ul>{visibleResult.unresolved_issues.map((issue, index) => <li key={index}>{issue}</li>)}</ul> : '暂无未解决问题。'}
        </Card>}
        {view && <Card title="设计假设与风险">
          {view.design_assumptions.length ? <ul className="code-assumptions">
            {view.design_assumptions.map((item) => (
              <li key={item.id}>
                <strong>{item.id} · {item.open_question}</strong> <Tag>{item.risk_level ? riskLabels[item.risk_level] : '未评定'}</Tag>
                {item.adopted_approach && <div>当前采用方案 · {item.adopted_approach}</div>}
                <div>潜在影响 · {item.potential_impact}</div>
              </li>
            ))}
          </ul> : '暂无设计假设。'}
        </Card>}
      </div>
    </>
  )
}
