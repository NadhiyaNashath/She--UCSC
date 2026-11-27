import { useCallback } from 'react'

import { ApiRequestError } from '../../../services/api/client'
import { AuthError } from '../../../services/auth/AuthError'
import { useAuth } from '../../account/authContext'

// Returns true when the error means the session has ended, after starting the sign-out.
export function useSessionGuard(): (error: unknown) => boolean {
  const { expireSession } = useAuth()
  return useCallback((error: unknown) => {
    const expired = (error instanceof ApiRequestError && error.status === 401)
      || (error instanceof AuthError && error.kind === 'expired')
    if (expired) void expireSession()
    return expired
  }, [expireSession])
}
