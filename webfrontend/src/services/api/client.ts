import { env } from '../../config/env'

export class ApiRequestError extends Error {
  readonly status: number
  constructor(status: number) {
    super(`HTTP ${status}`)
    this.name = 'ApiRequestError'
    this.status = status
  }
}

// Backend paths have no /api/v1 prefix (project/README.md). Status 0 means the request never completed.
export async function apiGet(path: string, accessToken: string, timeoutMs = 15_000): Promise<unknown> {
  if (!env.apiBaseUrl) throw new ApiRequestError(-1)
  const controller = new AbortController()
  const timer = setTimeout(() => { controller.abort() }, timeoutMs)
  try {
    const response = await fetch(`${env.apiBaseUrl}${path}`, {
      headers: { Accept: 'application/json', Authorization: `Bearer ${accessToken}` },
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
