import { Alert, Button, Empty, Input, Modal, Select, Space, Spin, Tabs, Tag, message } from 'antd'
import { useEffect, useMemo, useRef, useState } from 'react'
import { platformRequest } from './platformApi'
import { RunDiagnosisPanel } from './RunDiagnosisPanel'

type Run = {
  id: number; name: string; state: string; startTime?: string; endTime?: string; duration?: string
  workerGroup?: string; tenantCode?: string; environmentCode?: number; runTimes?: number
  parameters?: { globalParams?: unknown; localParams?: unknown }
}
type Task = {
  id: number; name: string; taskType: string; state: string; host?: string
  workerGroup?: string; environmentCode?: number; retryTimes?: number; maxRetryTimes?: number
}
type RunList = { runs: Run[]; warning?: string }
type RunDetail = { run: Run; tasks: Task[]; warning?: string }
type TaskLog = { text: string; log_hash?: string; complete: boolean; cached: boolean; more: boolean; task: Task; warning?: string }

const statuses: Record<string, [string, string]> = {
  SUCCESS: ['成功', 'success'], FAILURE: ['失败', 'error'], DISPATCH_FAILED: ['派发失败', 'error'],
  RUNNING_EXECUTION: ['运行中', 'processing'], SUBMITTED_SUCCESS: ['等待执行', 'processing'],
  WAITING_THREAD: ['等待线程', 'processing'], WAITING_DEPEND: ['等待依赖', 'processing'],
  DELAY_EXECUTION: ['延迟执行', 'processing'], READY_PAUSE: ['准备暂停', 'warning'],
  PAUSE: ['已暂停', 'warning'], STOP: ['已停止', 'default'], KILL: ['已终止', 'default'],
  FORCED_SUCCESS: ['强制成功', 'success'], SKIPPED: ['已跳过', 'default'],
}
const levels = ['ALL', 'ERROR', 'WARN', 'INFO', 'DEBUG', 'TRACE', 'OTHER']
const statusTag = (state: string) => <Tag color={statuses[state]?.[1]}>{statuses[state]?.[0] ?? (state || '未知')}</Tag>
const active = (state: string) => statuses[state]?.[1] === 'processing' || ['READY_STOP', 'NEED_FAULT_TOLERANCE'].includes(state)
const failure = (task: Task) => statuses[task.state]?.[1] === 'error'

export function WorkflowRunDialog({ endpoint, name, environment, onClose }: {
  endpoint: string; name: string; environment: string; onClose: () => void
}) {
  const [list, setList] = useState<RunList>()
  const [runId, setRunId] = useState<number>()
  const [taskId, setTaskId] = useState<number>()
  const [detail, setDetail] = useState<RunDetail>()
  const [log, setLog] = useState<TaskLog>()
  const [listError, setListError] = useState('')
  const [detailError, setDetailError] = useState('')
  const [logError, setLogError] = useState('')
  const [syncing, setSyncing] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [keyword, setKeyword] = useState('')
  const [level, setLevel] = useState('ALL')
  const [tab, setTab] = useState('log')
  const [focusedLine, setFocusedLine] = useState<number>()
  const consoleRef = useRef<HTMLDivElement>(null)
  const [feedback, feedbackContext] = message.useMessage()

  useEffect(() => {
    let current = true
    async function load() {
      let cached: RunList | undefined
      try {
        cached = await platformRequest<RunList>(endpoint)
        if (!current) return
        setList(cached)
        const result = await platformRequest<RunList>(endpoint, 'POST')
        if (!current) return
        setList(result)
        setRunId((selected) => selected ?? result.runs[0]?.id)
      } catch (error) {
        if (!current) return
        setListError((error as Error).message)
        setRunId((selected) => selected ?? cached?.runs[0]?.id)
      }
    }
    void load()
    return () => { current = false }
  }, [endpoint])

  useEffect(() => {
    if (runId === undefined) return
    let current = true
    let timer: number | undefined
    const url = `${endpoint}/${runId}`
    function display(result: RunDetail) {
      if (!current) return
      setDetail(result)
      setTaskId((selected) => result.tasks.some((task) => task.id === selected) ? selected
        : (result.tasks.find(failure) ?? result.tasks[0])?.id)
    }
    async function sync() {
      try {
        const result = await platformRequest<RunDetail>(url, 'POST')
        if (!current) return
        display(result)
        if (!result.warning && active(result.run.state)) timer = window.setTimeout(() => void sync(), 6000)
      } catch (error) {
        if (current) setDetailError((error as Error).message)
      }
    }
    async function load() {
      try {
        const cached = await platformRequest<RunDetail>(url)
        if (!current) return
        display(cached)
        if (!cached.tasks.length || !cached.run.parameters || active(cached.run.state)) await sync()
      } catch (error) {
        if (current) setDetailError((error as Error).message)
      }
    }
    void load()
    return () => { current = false; window.clearTimeout(timer) }
  }, [endpoint, runId])

  useEffect(() => {
    if (taskId === undefined || runId === undefined) return
    let current = true
    let timer: number | undefined
    const url = `${endpoint}/${runId}/tasks/${taskId}/log`
    async function sync() {
      if (!current) return
      setSyncing(true)
      setLogError('')
      try {
        const result = await platformRequest<TaskLog>(url, 'POST')
        if (!current) return
        setLog(result)
        if (result.more || active(result.task.state)) {
          timer = window.setTimeout(() => void sync(), result.more ? 150 : result.warning ? 8000 : 4000)
        }
      } catch (error) {
        if (current) setLogError((error as Error).message)
      } finally {
        if (current) setSyncing(false)
      }
    }
    async function load() {
      try {
        const result = await platformRequest<TaskLog>(url)
        if (!current) return
        setLog(result)
        if (!result.complete || refresh > 0) await sync()
      } catch (error) {
        if (current) setLogError((error as Error).message)
      }
    }
    void load()
    return () => { current = false; window.clearTimeout(timer) }
  }, [endpoint, runId, taskId, refresh])

  const run = detail?.run ?? list?.runs.find((item) => item.id === runId)
  const task = log?.task ?? detail?.tasks.find((item) => item.id === taskId)
  const visibleLines = useMemo(() => {
    let previous = 'OTHER'
    return (log?.text ?? '').split(/\n(?!$)/).map((line, index) => {
      const match = line.match(/(?:^|[\s\[])\b(ERROR|FATAL|WARN(?:ING)?|INFO|DEBUG|TRACE)\b(?=[\s\]:]|$)/i)?.[1].toUpperCase()
      if (match) previous = match === 'FATAL' ? 'ERROR' : match === 'WARNING' ? 'WARN' : match
      return { line: line.replace(/\n$/, ''), number: index + 1, level: previous }
    }).filter((entry) => (level === 'ALL' || level === entry.level)
      && entry.line.toLocaleLowerCase().includes(keyword.trim().toLocaleLowerCase()))
  }, [log?.text, keyword, level])

  useEffect(() => {
    if (tab !== 'log' || focusedLine == null) return
    const frame = window.requestAnimationFrame(() => {
      consoleRef.current?.querySelector(`[data-log-line="${focusedLine}"]`)?.scrollIntoView({ block: 'center' })
    })
    return () => window.cancelAnimationFrame(frame)
  }, [tab, focusedLine, visibleLines])

  function focusEvidence(line: number, hash?: string) {
    if (!log?.text || (hash && log.log_hash && hash !== log.log_hash)) {
      void feedback.warning('当前日志快照已变化，无法准确定位该历史证据。')
      return
    }
    setKeyword('')
    setLevel('ALL')
    setFocusedLine(line)
    setTab('log')
  }

  function download() {
    if (!log?.text) return
    const url = URL.createObjectURL(new Blob([log.text], { type: 'text/plain;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `workflow-${runId}-task-${taskId}.log`
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return <Modal open title="工作流运行日志" width="90vw" footer={null} onCancel={onClose}>
    {feedbackContext}
    <Space direction="vertical" size="middle" className="workflow-run-dialog">
      <Space wrap>
        <strong>{name}</strong>
        <Tag>{environment}</Tag>
        <Select aria-label="历史运行实例" placeholder="选择运行实例" loading={!list && !listError}
          style={{ minWidth: 240 }} value={runId}
          options={list?.runs.map((item) => ({ value: item.id, label: `#${item.id} · ${item.startTime ?? item.name}` }))}
          onChange={(id) => { setRunId(id); setDetail(undefined); setTaskId(undefined); setLog(undefined); setDetailError(''); setLogError(''); setRefresh(0); setFocusedLine(undefined) }} />
        {run && statusTag(run.state)}
      </Space>
      {run && <Space wrap size="large" className="workflow-run-meta">
        <span>开始时间 {run.startTime ?? '—'}</span><span>结束时间 {run.endTime ?? '—'}</span>
        <span>耗时 {run.duration || '—'}</span>
      </Space>}
      {(listError || list?.warning || detailError || detail?.warning) && <Alert type="warning" showIcon
        message={listError || detailError || detail?.warning || list?.warning} />}
      {runId === undefined ? list ? <Empty description="暂无运行实例" /> : !listError && <Spin />
        : <div className="workflow-run-layout">
          <aside aria-label="任务节点">
            <strong>任务节点</strong>
            <div className="workflow-run-task-list">
              {detail?.tasks.map((node) => <button type="button" key={node.id}
                className="workflow-run-node" aria-pressed={node.id === taskId}
                onClick={() => { if (node.id !== taskId) { setTaskId(node.id); setLog(undefined); setLogError(''); setRefresh(0); setFocusedLine(undefined) } }}>
                <span>{node.name}<small>{node.taskType}</small></span>{statusTag(node.id === taskId && task ? task.state : node.state)}
              </button>)}
              {!detail?.tasks.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无任务节点" />}
            </div>
          </aside>
          <Tabs activeKey={tab} onChange={setTab} items={[
            { key: 'log', label: '运行日志', children: <Space direction="vertical" className="workflow-run-dialog">
              <Space wrap>
                <Input allowClear aria-label="搜索日志" placeholder="搜索日志关键词" value={keyword}
                  onChange={(event) => setKeyword(event.target.value)} />
                <Select aria-label="日志级别" style={{ minWidth: 100 }} value={level} onChange={setLevel}
                  options={levels.map((value) => ({ value, label: value === 'ALL' ? '全部级别' : value === 'OTHER' ? '其他' : value }))} />
                <Button aria-label="同步" disabled={!task} loading={syncing} onClick={() => setRefresh((value) => value + 1)}>同步</Button>
                <Button aria-label="复制" disabled={!log?.text} onClick={() => void navigator.clipboard.writeText(log?.text ?? '')
                  .then(() => feedback.success('已复制日志'), () => feedback.error('复制失败'))}>复制</Button>
                <Button aria-label="下载" disabled={!log?.text} onClick={download}>下载</Button>
              </Space>
              {(logError || log?.warning) && <Alert type="warning" message={logError || log?.warning}
                description={log?.cached ? '当前显示已保存的日志。' : undefined} />}
              <div ref={consoleRef} className="workflow-run-console" aria-label="任务运行日志">
                {log?.text && visibleLines.length ? visibleLines.map(({ line, number, level: lineLevel }) =>
                  <div key={number} data-log-line={number} data-focused={focusedLine === number ? true : undefined}
                    className={lineLevel === 'ERROR' ? 'workflow-run-error' : undefined}>
                    <span aria-hidden="true">{number}</span><code>{line}</code>
                  </div>) : <p>{syncing ? '正在同步日志…' : log?.text ? '没有匹配的日志行。' : '暂无日志。'}</p>}
              </div>
            </Space> },
            { key: 'parameters', label: '运行参数', children: <div>
              <dl className="deployment-target">
                <dt>工作流实例 ID</dt><dd>{run?.id}</dd>
                <dt>任务实例 ID</dt><dd>{task?.id ?? '—'}</dd>
                <dt>执行环境</dt><dd>{[task?.workerGroup ?? run?.workerGroup, task?.host,
                  (task?.environmentCode ?? run?.environmentCode ?? -1) > 0 ? task?.environmentCode ?? run?.environmentCode : undefined,
                  run?.tenantCode].filter(Boolean).join(' · ') || '—'}</dd>
                <dt>任务重试次数</dt><dd>{task?.retryTimes ?? '—'}{task?.maxRetryTimes != null ? ` / ${task.maxRetryTimes}` : ''}</dd>
              </dl>
              {run?.parameters ? <pre className="workflow-run-parameters">{JSON.stringify({
                全局参数: run.parameters.globalParams, 任务参数: run.parameters.localParams,
              }, null, 2)}</pre> : <Empty description="暂无实际运行参数" />}
            </div> },
            { key: 'diagnosis', label: 'AI 诊断', children: taskId != null && runId != null
              ? <RunDiagnosisPanel key={`${runId}/${taskId}`} endpoint={`${endpoint}/${runId}/tasks/${taskId}/diagnoses`}
                  complete={Boolean(log?.complete)} onEvidence={focusEvidence} /> : <Empty description="请选择任务节点" /> },
          ]} />
        </div>}
    </Space>
  </Modal>
}
