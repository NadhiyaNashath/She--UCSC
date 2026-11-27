import type { Session } from '@supabase/supabase-js'

import { env } from '../../config/env'
import { ApiRequestError, apiGet } from '../api/client'
import { AuthError, toAuthError } from './AuthError'
import { getSupabaseClient } from './supabaseClient'

export interface Officer {
  id: string
  email: string
  name: string
  country: string
}

const LOGIN_TIMEOUT_MS = 30_000

function validSession(session: Session | null): session is Session {
  return Boolean(session?.user?.id && session.access_token && !/^sb_/.test(session.access_token)
    && session.expires_at && session.expires_at * 1000 > Date.now())
}

// Usability gate only, like the mobile app's traveller check. FastAPI verifies the JWT and enforces the role.
function isOfficer(session: Session) {
  return session.user.app_metadata?.role === 'officer'
}

async function signOutLocally() {
  try { await getSupabaseClient().auth.signOut({ scope: 'local' }) } catch { /* Fail closed regardless. */ }
}

// The backend is the authority: GET /auth/me verifies the token against the same Supabase project and reads the
// officer's profile (officer provisioning must create one, see project/ARCHITECTURE.md section 9).
async function confirmWithBackend(session: Session): Promise<Officer> {
  let body: unknown
  try {
    body = await apiGet('/auth/me', session.access_token)
  } catch (error) {
    const status = error instanceof ApiRequestError ? error.status : 0
    if (status === -1) throw new AuthError('configuration')
    if (status === 401) throw new AuthError('expired')
    if (status === 403) throw new AuthError('role')
    if (status === 404) throw new AuthError('profile')
    if (status === 0) throw new AuthError('network')
    throw new AuthError('generic')
  }
  const me = body as { id?: unknown; email?: unknown; role?: unknown; country?: unknown } | null
  if (!me || me.id !== session.user.id || typeof me.email !== 'string' || typeof me.country !== 'string') {
    throw new AuthError('generic')
  }
  if (me.role !== 'officer') throw new AuthError('role')
  const displayName: unknown = session.user.user_metadata?.display_name
  return {
    id: me.id,
    email: me.email,
    name: typeof displayName === 'string' && displayName.trim() ? displayName.trim() : me.email,
    country: me.country,
  }
}

async function admit(session: Session): Promise<Officer> {
  try {
    if (!validSession(session)) throw new AuthError('expired')
    if (!isOfficer(session)) throw new AuthError('role')
    return await confirmWithBackend(session)
  } catch (error) {
    // Any failure after Supabase issued a session must not leave that session behind.
    await signOutLocally()
    throw toAuthError(error)
  }
}

export const officerAuth = {
  isConfigured(): boolean {
    return Boolean(env.supabaseUrl && env.supabasePublishableKey && env.apiBaseUrl)
  },

  async restore(): Promise<Officer | null> {
    try {
      const { data, error } = await getSupabaseClient().auth.getSession()
      if (error) throw error
      return data.session ? await admit(data.session) : null
    } catch (error) { throw toAuthError(error) }
  },

  async logIn(email: string, password: string): Promise<Officer> {
    let timer: ReturnType<typeof setTimeout> | undefined
    const timeout = new Promise<never>((_resolve, reject) => {
      timer = setTimeout(() => { reject(new AuthError('network')) }, LOGIN_TIMEOUT_MS)
    })
    try {
      const attempt = (async () => {
        const { data, error } = await getSupabaseClient().auth.signInWithPassword({ email, password })
        if (error) throw error
        if (!data.session) throw new AuthError('generic')
        return admit(data.session)
      })()
      return await Promise.race([attempt, timeout])
    } catch (error) {
      throw toAuthError(error)
    } finally {
      clearTimeout(timer)
    }
  },

  async logOut(): Promise<void> {
    await signOutLocally()
  },

  // Read the token on demand for each request; never keep it in React state, URLs or query keys.
  async getAccessToken(): Promise<string> {
    const { data } = await getSupabaseClient().auth.getSession()
    if (!validSession(data.session) || !isOfficer(data.session)) throw new AuthError('expired')
    return data.session.access_token
  },

  // Reports sign-outs from Supabase (another tab, revoked refresh token). No SDK calls inside the callback.
  onSignedOut(listener: () => void): () => void {
    const { data } = getSupabaseClient().auth.onAuthStateChange((event) => {
      if (event === 'SIGNED_OUT') listener()
    })
    return () => { data.subscription.unsubscribe() }
  },
}
