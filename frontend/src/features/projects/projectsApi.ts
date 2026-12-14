export const projectStatusLabels = {
  in_progress: '进行中',
  completed: '已完成',
  archived: '已归档',
} as const

export type ProjectStatus = keyof typeof projectStatusLabels

export type ProjectValues = {
  name: string
  description: string
  status: ProjectStatus
}

export type ProjectDelivery = {
  requirement_number: string | null
  requirement_version: string | null
  developer_name: string | null
  reviewer_name: string | null
  document_version: string
}

export type Project = ProjectValues & ProjectDelivery & {
  id: string
  created_at: string
  updated_at: string
}

async function request<T>(path: string, signal?: AbortSignal, method = 'GET', values?: ProjectValues | ProjectDelivery): Promise<T> {
  const response = await fetch(`/api/projects${path}`, {
    signal,
    method,
    headers: values ? { 'Content-Type': 'application/json' } : undefined,
    body: values ? JSON.stringify(values) : undefined,
  })
  if (!response.ok) {
    if (response.status === 404) throw new Error('项目不存在或已删除。')
    if (response.status === 422) throw new Error('提交内容不符合要求，请检查后重试。')
    throw new Error('项目服务暂时不可用，请稍后重试。')
  }
  return response.status === 204 ? undefined as T : response.json()
}

export function listProjects(search: string, signal: AbortSignal) {
  return request<Project[]>(`?${new URLSearchParams({ q: search })}`, signal)
}

export function getProject(id: string, signal: AbortSignal) {
  return request<Project>(`/${encodeURIComponent(id)}`, signal)
}

export function saveProject(values: ProjectValues, id?: string) {
  return id
    ? request<Project>(`/${encodeURIComponent(id)}`, undefined, 'PUT', values)
    : request<Project>('', undefined, 'POST', values)
}

export function saveProjectDelivery(id: string, values: ProjectDelivery) {
  return request<Project>(`/${encodeURIComponent(id)}/delivery`, undefined, 'PUT', values)
}

export function deleteProject(id: string) {
  return request<void>(`/${encodeURIComponent(id)}`, undefined, 'DELETE')
}

export function projectError(error: unknown) {
  return error instanceof Error && !(error instanceof TypeError)
    ? error.message
    : '无法连接项目服务，请稍后重试。'
}
