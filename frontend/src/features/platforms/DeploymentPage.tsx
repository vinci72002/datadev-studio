import { Alert, Button, Card, Input, Modal, Popconfirm, Select, Space, Table, Tag } from 'antd'
import { useEffect, useState } from 'react'
import { BytebaseTargetFields, BytebaseTargetSummary } from './BytebaseTargetFields'
import { DolphinSchedulerTargetFields } from './DolphinSchedulerTargetFields'
import { WorkflowRunDialog } from './WorkflowRunDialog'
import { connectionsUrl, platformRequest } from './platformApi'
import type { Connection, Platform } from './platformApi'

type File = { path: string; language: string; description: string; capabilities?: string[] }
type Workflow = { name: string; tasks: { path: string; name: string; depends_on: string[] }[] }
type Mapping = { path: string; capability: string; connection_id: string; parameters: Record<string, string>; depends_on: string[] }
type Step = Mapping & { order: number; label: string; connection_name: string; platform: string }
type Review = {
  status: 'submitted' | 'draft' | 'failed' | 'canceled' | 'canceled_draft'; error?: string | null
  issue_url?: string; issue?: string; plan?: string; issue_status?: string; approval_status?: string; rollout_status?: string
  platform_title?: string | null; deployment_succeeded?: boolean
}
type WorkflowSubmission = {
  status: 'submitted' | 'failed'; error?: string; project?: string; workflow_name?: string
  workflow_code?: string; tasks?: string[]; workflow_url?: string; release_state?: string
}
type Plan = {
  environment: string; revision: string; steps: Step[]; status: string
  id?: string; created_at?: string; bytebase_review?: Review | null; dolphinscheduler_submission?: WorkflowSubmission | null
  workflow?: Workflow | null
}

const reviewStatus = {
  submitted: '已提交 Bytebase', draft: 'Bytebase 草稿', failed: '提交未完成',
  canceled: '工单已取消', canceled_draft: '草稿已取消',
}
const statuses: Record<string, string> = {
  CHECKING: '审批规则检查中', PENDING: '待处理', APPROVED: '已批准', SKIPPED: '无需审批',
  REJECTED: '已拒绝', OPEN: '进行中', DONE: '已完成', CANCELED: '已取消',
  NOT_STARTED: '尚未发布', CREATED: '发布计划已创建', RUNNING: '部署中', FAILED: '部署失败',
}
const isCanceledDraft = (review?: Review | null) =>
  review?.status === 'canceled_draft' || (review?.status === 'draft' && review.issue_status === 'CANCELED')

function ReviewStatus({ review }: { review?: Review | null }) {
  if (!review) return <Tag>已保存预览</Tag>
  if (review.deployment_succeeded) return <Tag color="success">部署成功</Tag>
  if (review.issue_status === 'CANCELED' || review.status === 'canceled' || review.status === 'canceled_draft') {
    return <Tag>{isCanceledDraft(review) ? '草稿已取消' : '工单已取消'}</Tag>
  }
  return <Space wrap>
    <Tag>{reviewStatus[review.status]}</Tag>
    {review.status === 'submitted' && review.approval_status && <Tag>{statuses[review.approval_status] ?? review.approval_status}</Tag>}
    {review.status === 'submitted' && review.issue_status && <Tag>{statuses[review.issue_status] ?? review.issue_status}</Tag>}
    {review.rollout_status && <Tag>{review.rollout_status.split(', ').map((value) => statuses[value] ?? value).join('、')}</Tag>}
  </Space>
}
type View = { ready: boolean; revision: string | null; files: File[]; plans: Plan[]; workflow?: Workflow | null }

export function DeploymentPage({ id }: { id: string }) {
  const url = `/api/projects/${id}/deployments`
  const [view, setView] = useState<View>()
  const [platforms, setPlatforms] = useState<Platform[]>([])
  const [connections, setConnections] = useState<Connection[]>([])
  const [environment, setEnvironment] = useState('开发')
  const [files, setFiles] = useState<Mapping[]>([])
  const [workflowTargets, setWorkflowTargets] = useState<Record<string, Record<string, string>>>({})
  const [savedGroups, setSavedGroups] = useState<Record<string, string>>({})
  const [historyId, setHistoryId] = useState<string>()
  const [runPlan, setRunPlan] = useState<Plan>()
  const [rename, setRename] = useState<{ plan: Plan; name: string; error?: string }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    void Promise.all([
      platformRequest<View>(url), platformRequest<Connection[]>(connectionsUrl),
      platformRequest<Platform[]>(connectionsUrl + '/catalog'),
    ]).then(([data, items, catalog]) => {
      setView(data)
      setConnections(items)
      setPlatforms(catalog)
    }).catch((failure: Error) => setError(failure.message))
  }, [url])

  const hasReviewHistory = Boolean(view?.plans.some((plan) => plan.bytebase_review?.issue || plan.bytebase_review?.plan))
  useEffect(() => {
    if (!hasReviewHistory || busy) return
    let active = true
    let timer: number
    async function syncHistory(activeOnly: boolean) {
      try {
        const reviews = await platformRequest<Partial<Record<string, Review>>>(
          url + '/history/refresh' + (activeOnly ? '?active_only=true' : ''), 'POST',
        )
        if (!active) return
        const withReview = (plan: Plan) => {
          const review = plan.id ? reviews[plan.id] : undefined
          return review ? { ...plan, bytebase_review: review } : plan
        }
        setView((current) => current && { ...current, plans: current.plans.map(withReview) })
      } catch (failure) {
        if (active) setError((failure as Error).message)
      } finally {
        if (active) timer = window.setTimeout(() => void syncHistory(true), 15000)
      }
    }
    void syncHistory(false)
    return () => { active = false; window.clearTimeout(timer) }
  }, [url, hasReviewHistory, busy])

  const environmentOptions = [...new Set(['开发', ...connections.map((item) => item.environment)])]
  const targets = connections.filter((item) => item.environment === environment)
  const options = targets.flatMap((item) => {
    const platform = platforms.find((entry) => entry.id === item.platform)
    return Object.entries(platform?.capabilities ?? {}).map(([key, capability]) => ({
      key, value: `${item.id}:${key}`, label: `${item.name} · ${capability.label}`, connection: item.id, platform: item.platform, capability,
    }))
  })

  const groups = new Map<string, Mapping[]>()
  for (const file of files) {
    if (!file.connection_id) continue
    const group = groups.get(file.connection_id) ?? []
    group.push(file)
    groups.set(file.connection_id, group)
  }

  function update(path: string, change: Partial<Mapping>) {
    const previous = files.find((item) => item.path === path)
    if (previous) setSavedGroups((current) => {
      const next = { ...current }
      delete next[previous.connection_id]
      if (change.connection_id) delete next[change.connection_id]
      return next
    })
    setHistoryId(undefined)
    setFiles((current) => current.map((item) => item.path === path ? { ...item, ...change } : item))
  }

  async function saveGroup(connection: string, group: Mapping[], original?: Plan, workflowName?: string) {
    setBusy(true)
    setError('')
    try {
      const plan = await platformRequest<Plan>(url + '/plans', 'POST', {
        environment: original?.environment ?? environment,
        revision: original?.revision ?? view?.revision,
        files: group.map(({ path, capability, connection_id, parameters, depends_on }) =>
          ({ path, capability, connection_id, parameters, depends_on })),
      })
      if (!plan.id) throw new Error('保存后未返回计划编号。')
      if (original && historyId) {
        setHistoryId(plan.id)
      } else {
        setSavedGroups((current) => ({ ...current, [connection]: plan.id! }))
        if (workflowName) setWorkflowTargets((current) => ({
          ...current, [connection]: { ...current[connection], workflow_name: workflowName },
        }))
      }
      if (original) setRename(undefined)
      setView((current) => current && ({ ...current, plans: [plan, ...current.plans] }))
    } catch (failure) {
      const message = (failure as Error).message
      if (original) setRename((current) => current && { ...current, error: message })
      else setError(message)
    } finally {
      setBusy(false)
    }
  }

  async function updateReview(plan: Plan, refresh = false) {
    if (!plan.id) return
    setBusy(true)
    setError('')
    try {
      const review = await platformRequest<Review>(
        url + `/plans/${plan.id}/bytebase-review` + (refresh ? '/refresh' : ''), 'POST', refresh ? undefined : {
          allow_automatic_rollout: true,
          retry_canceled_draft: isCanceledDraft(plan.bytebase_review),
        },
      )
      setView((current) => current && {
        ...current, plans: current.plans.map((item) => item.id === plan.id ? { ...item, bytebase_review: review } : item),
      })
      if (review.error) setError(review.error)
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function submitWorkflow(plan: Plan) {
    setBusy(true)
    setError('')
    try {
      const result = await platformRequest<WorkflowSubmission>(
        url + `/plans/${plan.id}/dolphinscheduler-submission`, 'POST',
      )
      const updated = { ...plan, dolphinscheduler_submission: result }
      setView((current) => current && {
        ...current, plans: current.plans.map((item) => item.id === plan.id ? updated : item),
      })
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function confirmReview(plan: Plan) {
    Modal.confirm({
      title: isCanceledDraft(plan.bytebase_review) ? '新建 Bytebase 工单并提交审核' : '提交 Bytebase 审核',
      content: <div>
        <p>目标数据库 · {plan.steps[0].parameters.database}</p>
        <ul>{plan.steps.map((step) => <li key={step.path}>{step.path}</li>)}</ul>
        <p>Bytebase 启用自动审批和自动发布时，确认后可能直接在目标数据库执行上述 SQL。</p>
      </div>,
      okText: '确认提交并允许自动部署', cancelText: '取消', onOk: () => updateReview(plan),
    })
  }

  async function removePlan(planId: string) {
    setBusy(true)
    setError('')
    try {
      await platformRequest<void>(`${url}/plans/${planId}`, 'DELETE')
      setView((current) => current && { ...current, plans: current.plans.filter((plan) => plan.id !== planId) })
      setHistoryId((current) => current === planId ? undefined : current)
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function renderSavedPlan(preview: Plan) {
    const canReview = Boolean(preview?.id && view?.ready && preview.revision === view.revision
      && preview.steps.length && preview.steps.every((step) => step.platform === 'bytebase'
        && step.capability === 'database_change' && step.path.toLowerCase().endsWith('.sql'))
      && !['submitted', 'canceled'].includes(preview.bytebase_review?.status ?? ''))

    const workflow = preview.dolphinscheduler_submission
    const isWorkflow = preview.steps.every((step) => step.capability === 'workflow_sql')
    const target = preview.steps[0]?.parameters
    const canSubmitWorkflow = Boolean(preview?.id && view?.ready && preview.revision === view.revision
      && isWorkflow && workflow?.status !== 'submitted')

    return <>
      <div className="deployment-preview-header">
        <Space wrap size={8}>
          <strong>{preview.environment}</strong>
          {workflow ? <Tag color={workflow.status === 'submitted' ? 'success' : 'error'}>
            {workflow.status === 'submitted' ? '海豚提交成功' : '海豚提交失败'}</Tag>
            : preview.bytebase_review ? <ReviewStatus review={preview.bytebase_review} />
            : <Tag>{preview.id ? '已保存' : '未保存'}</Tag>}
        </Space>
        <Space wrap size={8}>
          {canSubmitWorkflow && <Popconfirm title="提交 DolphinScheduler 工作流？"
            description="提交 SQL 任务定义，工作流保持下线，由工程师在海豚中完成后续配置。"
            onConfirm={() => submitWorkflow(preview)} okText="提交" cancelText="取消">
            <Button type="primary" loading={busy}>提交 DolphinScheduler</Button>
          </Popconfirm>}
          {workflow?.workflow_url && <Button href={workflow.workflow_url} target="_blank" rel="noreferrer">打开海豚工作流</Button>}
          {preview.id && canReview && (
            <Button type="primary" disabled={busy} onClick={() => confirmReview(preview)}>
              {isCanceledDraft(preview.bytebase_review) ? '新建工单并提交' : '提交 Bytebase 审核'}
            </Button>
          )}
          {(preview.bytebase_review?.issue || preview.bytebase_review?.plan) &&
            <Button disabled={busy} onClick={() => void updateReview(preview, true)}>刷新状态</Button>}
          {preview.bytebase_review?.issue_url && <Button href={preview.bytebase_review.issue_url}
            target="_blank" rel="noreferrer">打开 Bytebase 工单</Button>}
        </Space>
      </div>
      {isWorkflow && target && <p className="deployment-preview-meta">
        {target.submit_mode === 'append' ? '添加至工作流 ' + target.workflow_code : '创建工作流 ' + target.workflow_name}
        {' · 项目编码 '}{target.project}{' · 数据源 '}{target.data_source}
      </p>}
      <Table<Step> className="deployment-preview-table" rowKey="path" dataSource={preview.steps} pagination={false}
        scroll={{ x: 450 }} columns={[
          ...(preview.steps.length > 1 ? [{ title: '顺序', dataIndex: 'order', width: 68 }] : []),
          { title: '交付文件', width: '48%', render: (_, step) => <div className="deployment-preview-detail">
            <strong>{step.path}</strong><span className="deployment-preview-meta">{step.label}</span>
          </div> },
          { title: isWorkflow ? 'SQL 任务名称' : '部署目标', render: (_, step) => {
            if (isWorkflow) return step.parameters.task_name
            const capability = platforms.find((item) => item.id === step.platform)?.capabilities[step.capability]
            return <div className="deployment-preview-detail">
              <strong>{step.connection_name}</strong>
              {step.platform === 'bytebase'
                ? <BytebaseTargetSummary connection={step.connection_id} project={step.parameters.project}
                    database={step.parameters.database} />
                : <dl className="deployment-target">
                  {capability?.parameters.map(({ key, label }) => [
                    <dt key={`${key}-label`}>{label}</dt>, <dd key={key}>{step.parameters[key] || '—'}</dd>,
                  ])}
                </dl>}
            </div>
          } },
          ...(preview.steps.some((step) => step.depends_on.length > 0) ? [{
            title: '依赖', render: (_: unknown, step: Step) => <div className="deployment-preview-detail">
              {step.depends_on.length ? step.depends_on.map((path) => <span key={path}>{path}</span>) : '—'}
            </div>,
          }] : []),
        ]} />
      {workflow?.status === 'submitted' && <p>
        {workflow.project} · {workflow.workflow_name}（{workflow.workflow_code}） · 任务 {workflow.tasks?.join('、')}
        {workflow.release_state === 'OFFLINE' && ' · 下线'}
      </p>}
      {workflow?.error && <Alert type="error" showIcon message={workflow.error}
        action={!preview.workflow && target?.submit_mode === 'create' && workflow.error.startsWith('工作流名称已存在')
          && view?.ready && view.revision === preview.revision
          && <Button size="small" disabled={busy}
            onClick={() => setRename({ plan: preview, name: target.workflow_name })}>修改工作流名称</Button>} />}
      {preview.bytebase_review?.error && <p>{preview.bytebase_review.error}</p>}
    </>
  }

  function renderGroup(connection: string, group: Mapping[]) {
    const sqlTasks = group.filter((file) => file.capability === 'workflow_sql')
    const workflowOnly = sqlTasks.length === group.length
    const mixed = sqlTasks.length > 0 && !workflowOnly
    const configured = workflowTargets[connection] ?? { submit_mode: 'create' }
    const workflow = view?.workflow
    const target = workflow && configured.submit_mode === 'create'
      ? { ...configured, workflow_name: workflow.name } : configured
    const saved = view?.plans.find((plan) => plan.id === savedGroups[connection])
    const title = connections.find((item) => item.id === connection)?.name ?? connection
    const parametersReady = workflowOnly
      ? ['project', 'data_source', target.submit_mode === 'append' ? 'workflow_code' : 'workflow_name']
        .every((key) => target[key]?.trim()) && group.every((file) => file.parameters.task_name?.trim())
      : group.every((file) => options.find((option) => option.connection === connection && option.key === file.capability)
        ?.capability.parameters.every((field) => file.parameters[field.key]?.trim()))
    const paths = new Set(group.map((file) => file.path))
    const invalidDependency = group.some((file) => file.depends_on.some((path) => !paths.has(path)))
      || Boolean(workflowOnly && workflow && group.length !== workflow.tasks.length)

    return <Card size="small" title={title} key={connection} extra={saved && !saved.dolphinscheduler_submission
      && !saved.bytebase_review && <Button disabled={busy} onClick={() => setSavedGroups((current) => {
        const next = { ...current }
        delete next[connection]
        return next
      })}>编辑配置</Button>}>
      {saved ? renderSavedPlan(saved) : <Space direction="vertical" style={{ width: '100%' }}>
        {mixed && <Alert type="warning" message="同一海豚计划中的文件均须选择「工作流 SQL 任务」。请调整文件部署目标。" />}
        {invalidDependency && <Alert type="warning" message="请选择同一目标连接下的全部工作流节点及前置文件。" />}
        {workflowOnly && <div className="deployment-workflow-fields">
          <DolphinSchedulerTargetFields connection={connection} value={target} disabled={busy} workflowName={workflow?.name}
            onChange={(value) => setWorkflowTargets((current) => ({ ...current, [connection]: value }))} />
        </div>}
        {workflowOnly && <Alert type="info" message="SQL 任务仅使用文件的运行区。请先通过 Bytebase 发布所需的 DDL 和例程。" />}
        {workflowOnly && group.length > 1 && <Alert type="info"
          message="通过前置任务指定执行顺序。每个 SQL 文件是独立任务，需共用事务的语句应保留在同一个节点。" />}
        <Table<Mapping> rowKey="path" dataSource={group} pagination={false} scroll={{ x: 480 }} columns={[
          { title: '交付文件', dataIndex: 'path' },
          { title: workflowOnly ? 'SQL 任务名称' : '目标参数', render: (_, file) => workflowOnly
            ? <Input maxLength={100} disabled={busy || Boolean(workflow)} aria-label={`${file.path} SQL 任务名称`}
              value={file.parameters.task_name ?? ''} onChange={(event) =>
                update(file.path, { parameters: { task_name: event.target.value } })} />
            : options.some((option) => option.connection === connection && option.key === file.capability && option.platform === 'bytebase')
              ? <Space direction="vertical" style={{ width: '100%' }}>
                <BytebaseTargetFields connection={connection} path={file.path} value={file.parameters} disabled={busy}
                  onChange={(parameters) => update(file.path, { parameters })} />
              </Space> : '—' },
          ...(group.length > 1 || invalidDependency ? [{
            title: workflowOnly ? '前置任务' : '前置文件', render: (_: unknown, file: Mapping) =>
              <Select mode="multiple" allowClear disabled={busy || Boolean(workflow)} style={{ width: '100%', minWidth: 170 }}
                aria-label={`${file.path} 前置任务`} placeholder="选择前置文件（选填）" value={file.depends_on}
                options={group.filter((row) => row.path !== file.path).map((row) => ({ value: row.path,
                  label: workflowOnly ? row.parameters.task_name || row.path : row.path }))}
                onChange={(depends_on) => update(file.path, { depends_on })} />,
          }] : []),
        ]} />
        <Button type="primary" loading={busy}
          disabled={!view?.ready || !parametersReady || mixed || invalidDependency}
          onClick={() => void saveGroup(connection, workflowOnly
            ? group.map((file) => ({ ...file, parameters: { ...target, ...file.parameters } }))
            : group)}>保存计划</Button>
      </Space>}
    </Card>
  }

  return (
    <div className="analysis-panel">
      <h1>部署管理</h1>
      {runPlan?.id && <WorkflowRunDialog key={runPlan.id} endpoint={`${url}/plans/${runPlan.id}/runs`}
        name={runPlan.dolphinscheduler_submission?.workflow_name ?? 'DolphinScheduler'}
        environment={runPlan.environment} onClose={() => setRunPlan(undefined)} />}
      <Modal open={Boolean(rename)} title="修改工作流名称" okText="另存计划" cancelText="取消"
        confirmLoading={busy} closable={!busy} maskClosable={!busy}
        cancelButtonProps={{ disabled: busy }}
        okButtonProps={{ disabled: !rename?.name.trim() || rename.name.trim() === rename.plan.steps[0].parameters.workflow_name }}
        onCancel={() => { if (!busy) setRename(undefined) }}
        onOk={() => {
          if (!rename || busy) return
          const name = rename.name.trim()
          const { plan } = rename
          void saveGroup(plan.steps[0].connection_id, plan.steps.map((step) => ({
            ...step, parameters: { ...step.parameters, workflow_name: name },
          })), plan, name)
        }}>
        <Space direction="vertical" style={{ width: '100%' }}>
          <Input aria-label="新工作流名称" placeholder="输入新工作流名称" maxLength={100} disabled={busy}
            value={rename?.name ?? ''} onChange={(event) => setRename((current) =>
              current && { ...current, name: event.target.value, error: undefined })} />
          {rename?.error && <Alert type="error" showIcon message={rename.error} />}
        </Space>
      </Modal>
      {error && <Alert type="error" showIcon message={error} />}
      <Alert type="info" showIcon message="保存计划后可提交 Bytebase 审核，或向海豚提交下线工作流和 SQL 任务。" />
      {view && !view.ready && <Alert type="warning" showIcon message="请先准备与当前技术方案一致的项目代码。" />}
      <Card title="交付物与目标平台">
        <Space wrap>
          <label htmlFor="deployment-environment">环境：</label>
          <Select id="deployment-environment" placeholder="选择目标环境" style={{ minWidth: 190 }} disabled={busy}
            value={environment || undefined} options={environmentOptions.map((value) => ({ value }))}
            onChange={(value) => { setEnvironment(value); setFiles([]); setWorkflowTargets({}); setSavedGroups({}); setHistoryId(undefined) }} />
          <Button href="/platform-connections">管理平台连接</Button>
        </Space>
        <Table<File> className="deployment-files" rowKey="path" dataSource={view?.files ?? []} pagination={false} scroll={{ x: 950 }}
          rowSelection={{
            selectedRowKeys: files.map((item) => item.path),
            getCheckboxProps: () => ({ disabled: busy || !view?.ready || !environment }),
            onChange: (keys) => {
              setHistoryId(undefined)
              const affected = files.filter((file) => !keys.includes(file.path)).map((file) => file.connection_id)
              setSavedGroups((current) => Object.fromEntries(Object.entries(current).filter(([connection]) => !affected.includes(connection))))
              setFiles((old) => keys.map((key) => old.find((file) => file.path === key) ??
                { path: String(key), capability: '', connection_id: '', parameters: {}, depends_on: [] }))
            },
          }} columns={[
            { title: '可选文件', dataIndex: 'path' },
            { title: '文件职责', dataIndex: 'description' },
            { title: '目标平台与交付类型', width: 240, render: (_, file) => {
              const item = files.find((row) => row.path === file.path)
              return item && <Select aria-label={`${file.path} 目标平台`} style={{ width: '100%' }}
                disabled={busy} placeholder="选择连接与交付类型" options={options.filter((option) =>
                  option.key !== 'workflow' && option.key !== 'compute' && (!file.capabilities || file.capabilities.includes(option.key)))}
                value={item.connection_id ? `${item.connection_id}:${item.capability}` : undefined}
                onChange={(value) => {
                  const selected = options.find((option) => option.value === value)
                  if (selected) {
                    const task = selected.key === 'workflow_sql' ? view?.workflow?.tasks.find((entry) => entry.path === file.path) : undefined
                    const parameters: Record<string, string> = selected.key === 'workflow_sql'
                      ? { task_name: task?.name ?? file.path.split('/').at(-1)!.replace(/(?<=.)\.[^.]+$/, '') } : {}
                    update(file.path, { connection_id: selected.connection, capability: selected.key, parameters, depends_on: task?.depends_on ?? [] })
                  }
                }} />
            } },
          ]} />
      </Card>
      <Card title="部署计划预览">
        {historyId ? <>
          <Button onClick={() => setHistoryId(undefined)}>返回当前计划</Button>
          {view?.plans.filter((plan) => plan.id === historyId).map((plan) =>
            <Card size="small" key={plan.id} title={plan.steps[0]?.connection_name}>{renderSavedPlan(plan)}</Card>)}
        </> : <>
          {!groups.size && <p>选择交付文件并指定部署目标后，在这里配置计划。</p>}
          {files.some((file) => !file.connection_id) && <Alert type="info" message="部分已选文件尚未指定部署目标。" />}
          <Space direction="vertical" style={{ width: '100%' }}>
            {Array.from(groups, ([connection, group]) => renderGroup(connection, group))}
          </Space>
        </>}
      </Card>
      <Card title="部署历史">

        <Table<Plan> rowKey={(record) => record.id!} dataSource={view?.plans ?? []} pagination={false} columns={[
          { title: '目标环境', render: (_, plan) => <button className="deployment-history-link" type="button"
            aria-label={`查看 ${plan.environment} 部署计划`} onClick={() => setHistoryId(plan.id)}>{plan.environment}</button> },
          { title: '保存时间', render: (_, plan) => new Date(plan.created_at ?? '').toLocaleString('zh-CN') },
          { title: '文件数', render: (_, plan) => plan.steps.length },
          { title: '平台工单标题', render: (_, plan) => {
            const submission = plan.dolphinscheduler_submission
            if (submission?.workflow_url) return <a href={submission.workflow_url} target="_blank" rel="noreferrer">
              {submission.workflow_name}</a>
            const review = plan.bytebase_review
            if (!review?.platform_title) return '—'
            return review.issue_url
              ? <a href={review.issue_url} target="_blank" rel="noreferrer">{review.platform_title}</a>
              : review.platform_title
          } },
          { title: '运行日志', render: (_, plan) => {
            return plan.dolphinscheduler_submission?.status === 'submitted'
              ? <Button type="link" size="small" onClick={() => setRunPlan(plan)}>查看运行日志</Button> : '—'
          } },
          { title: '状态', render: (_, plan) => plan.dolphinscheduler_submission
            ? <Tag color={plan.dolphinscheduler_submission.status === 'submitted' ? 'success' : 'error'}>
              {plan.dolphinscheduler_submission.status === 'submitted' ? '海豚提交成功' : '海豚提交失败'}
            </Tag> : <ReviewStatus review={plan.bytebase_review} /> },
          { title: '操作', width: 82, render: (_, plan) => plan.id && (
            <Popconfirm title="删除这条部署历史？" description="此操作仅删除 DataDev Studio 的历史记录。"
              okText="删除" cancelText="取消" okButtonProps={{ danger: true }}
              onConfirm={() => removePlan(plan.id!)}>
              <Button size="small" danger disabled={busy}>删除</Button>
            </Popconfirm>
          ) },
        ]} />
      </Card>
    </div>
  )
}
