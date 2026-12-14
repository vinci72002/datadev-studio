import { useEffect, useState } from 'react'
import { platformRequest } from './platformApi'

type Option = { value: string; label: string }

export function usePlatformOptions(url: string) {
  const [result, setResult] = useState<{ url: string; options: Option[]; error?: string }>()
  useEffect(() => {
    if (!url) return
    let active = true
    void platformRequest<Option[]>(url).then((options) => {
      if (active) setResult({ url, options })
    }).catch((error: Error) => {
      if (active) setResult({ url, options: [], error: error.message })
    })
    return () => { active = false }
  }, [url])
  const current = url && result?.url === url ? result : undefined
  return { options: current?.options ?? [], error: current?.error, loading: Boolean(url && !current) }
}
