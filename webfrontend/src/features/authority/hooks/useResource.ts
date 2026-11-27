import { useCallback, useEffect, useRef, useState } from 'react'

import { useSessionGuard } from './useSessionGuard'

export interface Resource<T> {
  data?: T
  error?: unknown
  loading: boolean
  reload: () => void
}

interface Result<T> { key: string; version: number; data?: T; error?: unknown }

// A small fetch-on-view hook. Nothing is cached between views, so consent-dependent identity is read fresh
// every time. Data is only returned for the key it was loaded for: one case can never appear under another's id.
export function useResource<T>(key: string, load: () => Promise<T>): Resource<T> {
  const [result, setResult] = useState<Result<T> | undefined>()
  const [version, setVersion] = useState(0)
  const latest = useRef(load)
  const guard = useSessionGuard()

  useEffect(() => { latest.current = load })

  useEffect(() => {
    let active = true
    latest.current()
      .then((data) => { if (active) setResult({ key, version, data }) })
      .catch((error: unknown) => {
        if (!active || guard(error)) return
        setResult({ key, version, error })
      })
    return () => { active = false }
  }, [key, version, guard])

  const reload = useCallback(() => { setVersion((value) => value + 1) }, [])
  const sameKey = result?.key === key ? result : undefined
  const loading = !sameKey || sameKey.version !== version
  // While reloading, the previous data stays visible and an old error is hidden.
  return { data: sameKey?.data, error: loading ? undefined : sameKey?.error, loading, reload }
}
