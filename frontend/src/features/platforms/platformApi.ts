export type Platform = {
  id: string
  name: string
  api_ready: boolean
  auth_fields: { key: string; label: string; secret: boolean }[]
  capabilities: Record<string, { label: string; parameters: { key: string; label: string }[] }>
}

export type Connection = {
  id: string; platform: string; name: string; environment: string; api_url: string
  credential_configured: boolean; status: string
}

export const connectionsUrl = '/api/platform-connections'

export async function platformRequest<T>(path: string, method = 'GET', content?: object): Promise<T> {
  const response = await fetch(path, {
    method, cache: 'no-store',
    ...(content && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(content) }),
  })
  if (response.status === 204) return undefined as T
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : '请求失败，请检查输入。')
  }
  return body as T
}
