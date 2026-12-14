import { Alert, Select } from 'antd'
import { connectionsUrl } from './platformApi'
import { usePlatformOptions } from './usePlatformOptions'

function useTargets(connection: string, project?: string) {
  return usePlatformOptions(connection ? `${connectionsUrl}/${connection}/bytebase-targets` +
    (project ? '?' + new URLSearchParams({ project }) : '') : '')
}

export function BytebaseTargetFields({ connection, path, value, disabled, onChange }: {
  connection: string; path: string; value: Record<string, string>; disabled: boolean
  onChange: (value: Record<string, string>) => void
}) {
  const projects = useTargets(connection)
  const databases = useTargets(value.project ? connection : '', value.project)
  return <>
    <Select showSearch optionFilterProp="label" style={{ width: '100%' }}
      aria-label={`${path} 目标项目`} placeholder="选择目标项目" loading={projects.loading}
      disabled={disabled || projects.loading} options={projects.options} value={value.project}
      notFoundContent="没有可选项目"
      onChange={(project) => onChange({ project })} />
    <Select showSearch optionFilterProp="label" style={{ width: '100%' }}
      aria-label={`${path} 目标数据库`} placeholder="选择目标数据库" loading={databases.loading}
      disabled={disabled || !value.project || databases.loading} options={databases.options} value={value.database}
      notFoundContent="该项目没有可选数据库"
      onChange={(database) => onChange({ project: value.project, database })} />
    {(projects.error || databases.error) && <Alert type="error" message={projects.error || databases.error} />}
  </>
}

export function BytebaseTargetSummary({ connection, project, database }: {
  connection: string; project: string; database: string
}) {
  const projects = useTargets(connection)
  const databases = useTargets(project ? connection : '', project)
  const projectLabel = projects.options.find((option) => option.value === project)?.label ?? project.split('/').at(-1)
  const databaseLabel = databases.options.find((option) => option.value === database)?.label ?? database.split('/').at(-1)

  return <dl className="deployment-target">
    <dt>项目</dt><dd title={project}>{projectLabel || '—'}</dd>
    <dt>数据库</dt><dd title={database}>{databaseLabel || '—'}</dd>
  </dl>
}
