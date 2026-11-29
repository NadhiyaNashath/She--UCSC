import { env } from '../../config/env'

export class ApiRequestError extends Error {
  readonly status: number
  constructor(status: number) {
    super(`HTTP ${status}`)
    this.name = 'ApiRequestError'
    this.status = status
  }
}

// Backend paths have no /api/v1 prefix (project/README.md). Status -1 means the app is not configured,
// -2 an unexpected response shape, and 0 that the request never completed.
async function apiRequest(
  path: string, accessToken: string | undefined, init: RequestInit, timeoutMs: number, headers: Record<string, string> = {},
): Promise<unknown> {
  if (!env.apiBaseUrl) throw new ApiRequestError(-1)
  const controller = new AbortController()
  const timer = setTimeout(() => { controller.abort() }, timeoutMs)
  try {
    const response = await fetch(`${env.apiBaseUrl}${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...headers,
      },
      credentials: 'omit',
      cache: 'no-store',
      signal: controller.signal,
    })
    if (!response.ok) throw new ApiRequestError(response.status)
    return await response.json()
  } catch (error) {
    if (error instanceof ApiRequestError) throw error
    throw new ApiRequestError(0)
  } finally {
    clearTimeout(timer)
  }
}

export function apiGet(path: string, accessToken?: string, timeoutMs = 15_000): Promise<unknown> {
  return apiRequest(path, accessToken, { method: 'GET' }, timeoutMs)
}

// Never retried automatically: a request that timed out may still have been recorded.
export function apiPost(
  path: string, accessToken: string, body: unknown, headers: Record<string, string> = {}, timeoutMs = 15_000,
): Promise<unknown> {
  return apiRequest(path, accessToken, { method: 'POST', body: JSON.stringify(body) }, timeoutMs, headers)
}
