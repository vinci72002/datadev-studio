import { Alert, Breadcrumb, Spin } from 'antd'
import { useEffect, useState } from 'react'
import { getProject } from '../projects/projectsApi'
import { DocumentEditor } from './DocumentEditor'
import { MetadataEditor } from './MetadataEditor'
import { getSources, sourceError } from './sourcesApi'
import type { SavedSources } from './sourcesApi'

export function SourcesPage({ id, section }: { id: string; section: 'document' | 'metadata' }) {
  const [sources, setSources] = useState<SavedSources>()
  const [projectName, setProjectName] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    void Promise.all([getSources(id, controller.signal), getProject(id, controller.signal)])
      .then(([current, project]) => {
        setSources(current)
        setProjectName(project.name)
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(sourceError(failure))
      })
    return () => controller.abort()
  }, [id])

  return (
    <>
      {projectName && <Breadcrumb
        className="source-breadcrumb"
        items={[{ title: <a href={`/projects/${id}`}>{projectName}</a> }, { title: '项目工作台' }]}
      />}
      <h1>需求输入</h1>
      {error && <Alert type="error" showIcon message={error} />}
      {!sources && !error && <Spin aria-label="正在加载需求输入" />}
      {sources && (section === 'document'
        ? <DocumentEditor id={id} saved={sources.document} />
        : <MetadataEditor id={id} saved={sources.metadata} />)}
    </>
  )
}
