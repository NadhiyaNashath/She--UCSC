import { type PropsWithChildren, useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { AuthError, toAuthError } from '../../services/auth/AuthError'
import { type Officer, officerAuth } from '../../services/auth/officerAuth'
import { AuthContext } from './authContext'

interface State { status: 'loading' | 'ready'; officer: Officer | null; error: AuthError | null }

// Context mirrors only the officer profile and UI state; the Supabase SDK owns the session and tokens.
// The revision counter stops a slow restore or login from overwriting a newer result.
export function AuthProvider({ children }: PropsWithChildren) {
  const [state, setState] = useState<State>(() => officerAuth.isConfigured()
    ? { status: 'loading', officer: null, error: null }
    : { status: 'ready', officer: null, error: new AuthError('configuration') })
  const revision = useRef(0)

  useEffect(() => {
    if (!officerAuth.isConfigured()) return
    let active = true
    const counter = revision
    const initial = ++counter.current
    const unsubscribe = officerAuth.onSignedOut(() => {
      if (!active) return
      counter.current++
      setState((current) => ({ status: 'ready', officer: null, error: current.error }))
    })
    officerAuth.restore()
      .then((officer) => { if (active && counter.current === initial) setState({ status: 'ready', officer, error: null }) })
      .catch((error: unknown) => {
        if (active && counter.current === initial) setState({ status: 'ready', officer: null, error: toAuthError(error) })
      })
    return () => { active = false; counter.current++; unsubscribe() }
  }, [])

  const logIn = useCallback(async (email: string, password: string) => {
    const request = ++revision.current
    const officer = await officerAuth.logIn(email, password)
    if (revision.current === request) setState({ status: 'ready', officer, error: null })
    return officer
  }, [])

  const logOut = useCallback(async () => {
    revision.current++
    await officerAuth.logOut()
    setState({ status: 'ready', officer: null, error: null })
  }, [])

  const expireSession = useCallback(async () => {
    revision.current++
    await officerAuth.logOut()
    setState({ status: 'ready', officer: null, error: new AuthError('expired') })
  }, [])

  const value = useMemo(() => ({ ...state, logIn, logOut, expireSession }), [state, logIn, logOut, expireSession])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
