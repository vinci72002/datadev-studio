import { ArrowLeftOutlined } from '@ant-design/icons'
import { Alert, Button, Card, Descriptions, Spin, Tag } from 'antd'
import { useEffect, useState } from 'react'
import { getProject, projectError, projectStatusLabels } from './projectsApi'
import type { Project } from './projectsApi'
import { ProjectDeliveryCard } from './ProjectDeliveryCard'

export function ProjectWorkspace({ id }: { id: string }) {
  const [project, setProject] = useState<Project>()
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    void getProject(id, controller.signal)
      .then(setProject)
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(projectError(failure))
      })
    return () => controller.abort()
  }, [id])

  return (
    <>
      <Button type="link" icon={<ArrowLeftOutlined />} href="/">返回项目列表</Button>
      <h1>{project?.name ?? '项目工作台'}</h1>
      {error && <Alert type="error" showIcon message={error} />}
      {!project && !error && <Spin aria-label="正在加载项目" />}
      {project && (
        <div className="analysis-panel">
          <Card title="项目概况">
            <Descriptions column={1} items={[
              { key: 'status', label: '项目状态', children: <Tag>{projectStatusLabels[project.status]}</Tag> },
              { key: 'description', label: '项目描述', children: <span className="project-description">{project.description || '—'}</span> },
              { key: 'created', label: '创建时间', children: new Date(project.created_at).toLocaleString('zh-CN') },
              { key: 'updated', label: '更新时间', children: new Date(project.updated_at).toLocaleString('zh-CN') },
            ]} />
          </Card>
          <ProjectDeliveryCard project={project} onSaved={setProject} />
        </div>
      )}
    </>
  )
}
