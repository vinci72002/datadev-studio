import { ApiOutlined, AppstoreOutlined, RocketOutlined, CodeOutlined, FileTextOutlined, RobotOutlined, SolutionOutlined } from '@ant-design/icons'
import { Layout } from 'antd'
import { lazy, Suspense } from 'react'
import { DeploymentPage } from '../features/platforms/DeploymentPage'
import { PlatformPage } from '../features/platforms/PlatformPage'
import { HealthPanel } from '../features/health/HealthPanel'
import { ProjectList } from '../features/projects/ProjectList'
import { ProjectWorkspace } from '../features/projects/ProjectWorkspace'
import { RequirementsPage } from '../features/requirements/RequirementsPage'
import { SolutionPage } from '../features/solutions/SolutionPage'
import { SourcesPage } from '../features/sources/SourcesPage'

const CodePage = lazy(() => import('../features/code_generation/CodePage').then((module) => ({ default: module.CodePage })))

export function App() {
  const path = window.location.pathname.replace(/\/$/, '') || '/'
  const showPlatforms = path === '/platform-connections'
  const showHealth = path === '/health'
  const projectRoute = /^\/projects\/([a-fA-F0-9-]{36})(?:\/(analysis|solution|code|deployments|sources(?:\/(document|metadata))?))?$/.exec(path)
  const [, id, page, sourceTab] = projectRoute ?? []
  const projectUrl = `/projects/${id}`
  const sourcesUrl = `${projectUrl}/sources`
  const section = sourceTab === 'metadata' ? 'metadata' : 'document'
  const showSources = page?.startsWith('sources')

  return (
    <Layout className="studio">
      <Layout.Header className="studio-header">
        <img className="brand-mark" src="/ds.png" width={44} height={44} alt="" />
        <span className="brand-name">DataDev Studio</span>
      </Layout.Header>
      <Layout className="studio-body">
        <aside className="studio-sidebar">
          <nav aria-label={id ? '项目工作台导航' : '主导航'}>
            {id ? (
              <>
                <a href={projectUrl} aria-current={!page ? 'page' : undefined}><AppstoreOutlined /> 项目概况</a>
                <a href={`${sourcesUrl}/document`} aria-current={showSources && section === 'document' ? 'location' : undefined}>
                  <FileTextOutlined /> 需求输入
                </a>
                {showSources && (
                  <div className="studio-subnav">
                    <a href={`${sourcesUrl}/document`} aria-current={section === 'document' ? 'page' : undefined}>需求文档</a>
                    <a href={`${sourcesUrl}/metadata`} aria-current={section === 'metadata' ? 'page' : undefined}>数据库元数据</a>
                  </div>
                )}
                <a href={`${projectUrl}/analysis`} aria-current={page === 'analysis' ? 'page' : undefined}><RobotOutlined /> AI分析</a>
                <a href={`${projectUrl}/solution`} aria-current={page === 'solution' ? 'page' : undefined}><SolutionOutlined /> 技术方案</a>
                <a href={`${projectUrl}/code`} aria-current={page === 'code' ? 'page' : undefined}><CodeOutlined /> 代码生成</a>
                <a href={`${projectUrl}/deployments`} aria-current={page === 'deployments' ? 'page' : undefined}><RocketOutlined /> 部署管理</a>
                <a className="studio-back-link" href="/">返回项目列表</a>
              </>
            ) : (
              <>
                <a href="/" aria-current={!showHealth && !showPlatforms ? 'page' : undefined}><AppstoreOutlined /> 项目管理</a>
                <a href="/platform-connections" aria-current={showPlatforms ? 'page' : undefined}><ApiOutlined /> 平台连接</a>
                <a href="/health" aria-current={showHealth ? 'page' : undefined}><ApiOutlined /> 服务状态</a>
              </>
            )}
          </nav>
        </aside>
        <Layout.Content className="studio-content">
          {showHealth ? <><h1>运行状态</h1><HealthPanel /></>
            : showPlatforms ? <PlatformPage />
            : id ? (
              showSources ? <SourcesPage id={id} section={section} />
                : page === 'analysis' ? <RequirementsPage id={id} />
                  : page === 'solution' ? <SolutionPage id={id} />
                    : page === 'code' ? <Suspense fallback={<p>正在加载代码生成页面…</p>}><CodePage id={id} /></Suspense>
                      : page === 'deployments' ? <DeploymentPage id={id} />
                        : <ProjectWorkspace id={id} />
            ) : <ProjectList />}
        </Layout.Content>
      </Layout>
    </Layout>
  )
}
