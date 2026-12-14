import { Alert, Input, Select } from 'antd'
import { usePlatformOptions } from './usePlatformOptions'
import { connectionsUrl } from './platformApi'

export function DolphinSchedulerTargetFields({ connection, value, disabled, workflowName, onChange }: {
  connection: string; value: Record<string, string>; disabled: boolean
  workflowName?: string
  onChange: (value: Record<string, string>) => void
}) {
  const base = `${connectionsUrl}/${connection}/dolphinscheduler-targets?resource=`
  const projects = usePlatformOptions(base + 'projects')
  const sources = usePlatformOptions(base + 'datasources')
  const append = value.submit_mode === 'append'
  const workflows = usePlatformOptions(append && value.project ? base + 'workflows&project=' + value.project : '')
  const style = { width: '100%' }
  return <>
    <Select style={style} aria-label="提交方式" disabled={disabled}
      value={value.submit_mode} options={[{ value: 'create', label: '创建工作流' }, { value: 'append', label: '添加任务节点' }]}
      onChange={(submit_mode) => {
        const next: Record<string, string> = { ...value, submit_mode }
        delete next.workflow_code
        delete next.workflow_name
        onChange(next)
      }} />
    <Select showSearch optionFilterProp="label" style={style}
      aria-label="目标项目" placeholder="选择海豚项目" loading={projects.loading}
      disabled={disabled || projects.loading} options={projects.options} value={value.project}
      onChange={(project) => {
        const next: Record<string, string> = { ...value, project }
        delete next.workflow_code
        onChange(next)
      }} />
    {append ? <Select showSearch optionFilterProp="label" style={style} aria-label="已有工作流"
      placeholder="选择已有工作流" loading={workflows.loading} disabled={disabled || !value.project || workflows.loading}
      options={workflowName ? workflows.options.filter((option) => option.label === workflowName) : workflows.options} value={value.workflow_code}
      onChange={(workflow_code) => onChange({ ...value, workflow_code })} />
      : <Input aria-label="工作流名称" placeholder="新工作流名称" disabled={disabled || Boolean(workflowName)} maxLength={100}
        value={workflowName ?? value.workflow_name ?? ''} onChange={(event) => onChange({ ...value, workflow_name: event.target.value })} />}
    <Select showSearch optionFilterProp="label" style={style}
      aria-label="默认数据源" placeholder="选择默认数据源" loading={sources.loading}
      disabled={disabled || sources.loading} options={sources.options} value={value.data_source}
      onChange={(data_source) => onChange({ ...value, data_source })} />
    {(projects.error || sources.error || workflows.error) &&
      <Alert type="error" message={projects.error || sources.error || workflows.error} />}
  </>
}
