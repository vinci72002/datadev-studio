import type { SolutionResult, SolutionView } from '../solutions/solutionApi'

export type CodeFile = { path: string; language: string; description: string; content: string }

export type CodeView = {
  configured: boolean
  solution_ready: boolean
  stale: boolean
  edited: boolean
  revision: string | null
  file_count: number
  delivery_status: 'none' | 'ready' | 'stale' | 'blocked'
  review_status: 'none' | 'passed' | 'stale' | 'blocked'
  candidate: { result: NonNullable<CodeView['result']>; revision: string; edited: boolean } | null
  candidate_stale: boolean
  confirmed_decisions: string[]
  candidate_findings: CodeView['review_findings']
  review_findings: { path: string; rule: string; suggestion: string; blocking: boolean; severity: string; line: number | null }[]
  result_at: string | null
  result_model: string | null
  run: SolutionView['run']
  design_assumptions: SolutionResult['assumptions_and_risks']
  result: {
    project_name: string
    files: CodeFile[]
    implementation_notes: string[]
    unresolved_issues: string[]
  } | null
}

export function codeUrl(id: string) {
  return `/api/projects/${encodeURIComponent(id)}/code`
}

export async function codeRequest(
  id: string, action: 'read' | 'generate' | 'save', body?: object, signal?: AbortSignal,
): Promise<CodeView> {
  const [path, method] = { read: ['', 'GET'], generate: ['/generate', 'POST'], save: ['/file', 'PUT'] }[action]
  const response = await fetch(codeUrl(id) + path, {
    method, signal, cache: 'no-store',
    ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok || !payload) {
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : '暂时无法访问代码生成服务。')
  }
  return payload
}
