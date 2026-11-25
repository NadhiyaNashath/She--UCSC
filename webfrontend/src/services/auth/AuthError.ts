export type AuthErrorKind =
  | 'credentials' | 'role' | 'profile' | 'network' | 'rateLimit' | 'configuration' | 'expired' | 'generic'

// Carries only a fixed kind. Upstream messages, payloads and tokens are never kept.
export class AuthError extends Error {
  readonly kind: AuthErrorKind
  constructor(kind: AuthErrorKind) {
    super(kind)
    this.name = 'AuthError'
    this.kind = kind
  }
}

export function toAuthError(error: unknown): AuthError {
  if (error instanceof AuthError) return error
  const details = error as { status?: number; name?: string; code?: string } | null
  if (details?.status === 429 || details?.code === 'over_request_rate_limit') return new AuthError('rateLimit')
  // Never distinguish unknown email, wrong password or unconfirmed email.
  if (details?.status === 400 || details?.status === 401 || details?.code === 'invalid_credentials') {
    return new AuthError('credentials')
  }
  if (error instanceof TypeError || details?.name === 'AuthRetryableFetchError' || details?.status === 0) {
    return new AuthError('network')
  }
  return new AuthError('generic')
}

export const authErrorKey = (error: AuthError) => `auth.errors.${error.kind}`
