import { useEffect, useState } from 'react'
import { stageRequest } from './requirementsApi'
import type { StageViews } from './requirementsApi'

export function useStageAnalysis<S extends keyof StageViews>(id: string, stage: S, dependency?: string) {
  const [view, setView] = useState<StageViews[S]>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const runStatus = view?.run?.status

  useEffect(() => {
    const controller = new AbortController()
    void stageRequest(id, stage, 'GET', controller.signal)
      .then((latest) => {
        if (!controller.signal.aborted) setView(latest)
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure.message)
      })
    return () => controller.abort()
  }, [id, stage, dependency])

  useEffect(() => {
    if (busy || runStatus !== 'running') return
    const controller = new AbortController()
    let timer: number | undefined
    async function refresh() {
      try {
        const latest = await stageRequest(id, stage, 'GET', controller.signal)
        if (!controller.signal.aborted) {
          setView(latest)
          if (latest.run?.status === 'running') timer = window.setTimeout(() => void refresh(), 2500)
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError((failure as Error).message)
      }
    }
    timer = window.setTimeout(() => void refresh(), 2500)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [id, stage, busy, runStatus])

  async function analyze() {
    setBusy(true)
    setError('')
    try {
      setView(await stageRequest(id, stage, 'POST'))
    } catch (failure) {
      setError((failure as Error).message)
      const latest = await stageRequest(id, stage, 'GET').catch(() => undefined)
      if (latest) setView(latest)
    } finally {
      setBusy(false)
    }
  }

  return { view, running: busy || runStatus === 'running', busy, error, analyze }
}
