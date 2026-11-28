import { createContext, useContext } from 'react'

import type { AuthError } from '../../services/auth/AuthError'
import type { Officer } from '../../services/auth/officerAuth'

export interface AuthContextValue {
  // 'loading' only until the first session restore finishes.
  status: 'loading' | 'ready'
  officer: Officer | null
  // Why the last restore or sign-in ended without a session, for example a non-officer account.
  error: AuthError | null
  logIn: (email: string, password: string) => Promise<Officer>
  logOut: () => Promise<void>
  // The backend or SDK reported that the session is no longer valid: sign out and explain on the login page.
  expireSession: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}
