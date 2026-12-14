export type Dialect = 'postgres' | 'mysql'

export type SourceText = { text: string; filename: string | null }

export type ColumnMetadata = {
  name: string
  data_type: string
  primary_key: boolean
  comment: string | null
}

export type TableMetadata = {
  name: string
  schema_name: string | null
  database_name: string | null
  columns: ColumnMetadata[]
}

export type SavedDocument = SourceText & { updated_at: string }
export type DdlInput = SourceText & { dialect: Dialect }
export type DdlPreview = DdlInput & { tables: TableMetadata[] }
export type SavedMetadata = DdlPreview & { updated_at: string }

export type SavedSources = {
  document: SavedDocument | null
  metadata: SavedMetadata | null
}

async function request<T>(id: string, path = '', options?: RequestInit): Promise<T> {
  const response = await fetch(`/api/projects/${encodeURIComponent(id)}/sources${path}`, options)
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    if (typeof body?.detail === 'string') throw new Error(body.detail)
    if (response.status === 413) throw new Error('单个文件不能超过 5 MiB。')
    if (response.status === 422) throw new Error('请检查内容是否为空、格式是否正确或超出长度限制。')
    throw new Error('需求输入服务暂时不可用，请稍后重试。')
  }
  return response.json()
}

export function getSources(id: string, signal: AbortSignal) {
  return request<SavedSources>(id, '', { signal, cache: 'no-store' })
}

export function uploadSource(id: string, file: File, kind: 'document'): Promise<SourceText>
export function uploadSource(id: string, file: File, kind: 'metadata', dialect: Dialect): Promise<DdlPreview>
export function uploadSource(id: string, file: File, kind: 'document' | 'metadata', dialect?: Dialect) {
  const body = new FormData()
  body.set('file', file)
  if (dialect) body.set('dialect', dialect)
  if (kind === 'document') return request<SourceText>(id, '/document/import', { method: 'POST', body })
  return request<DdlPreview>(id, '/metadata/import', { method: 'POST', body })
}

export function parseMetadata(id: string, body: DdlInput) {
  return request<DdlPreview>(id, '/metadata/parse', jsonRequest('POST', body))
}

export function saveDocument(id: string, body: SourceText) {
  return request<SavedDocument>(id, '/document', jsonRequest('PUT', { text: body.text, filename: body.filename }))
}

export function saveMetadata(id: string, body: DdlInput) {
  return request<SavedMetadata>(id, '/metadata', jsonRequest('PUT', { text: body.text, filename: body.filename, dialect: body.dialect }))
}

function jsonRequest(method: 'POST' | 'PUT', body: SourceText | DdlInput): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export function sourceError(error: unknown) {
  return error instanceof Error && !(error instanceof TypeError)
    ? error.message
    : '无法连接需求输入服务，请稍后重试。'
}
