// Public browser configuration only. Every VITE_* value is bundled into the page.
export interface WebEnvironment {
  supabaseUrl?: string
  supabasePublishableKey?: string
  apiBaseUrl?: string
  dataMode: 'mock' | 'api'
}

// A plain loop instead of a regex, so there is no backtracking on long input.
function trimTrailingSlashes(value: string): string {
  let end = value.length
  while (end > 0 && value[end - 1] === '/') end--
  return value.slice(0, end)
}

function cleanOrigin(value: string | undefined, protocols: string[]): string | undefined {
  const trimmed = value?.trim()
  if (!trimmed) return undefined
  try {
    const url = new URL(trimmed)
    const ok = protocols.includes(url.protocol) && !url.username && !url.password && !url.search && !url.hash
    return ok ? trimTrailingSlashes(trimmed) : undefined
  } catch {
    return undefined
  }
}

export function parseEnvironment(values: Record<string, string | undefined>): WebEnvironment {
  const key = values.VITE_SUPABASE_PUBLISHABLE_KEY?.trim()
  // Real data unless sample data is asked for by name. API mode never falls back to samples: an officer must
  // never act on a fictional case, and an outage must show as an error, not be hidden.
  const mode = values.VITE_DATA_MODE?.trim() || 'api'
  // Fail loudly: a typo must not quietly show sample cases to someone who asked for backend data.
  if (mode !== 'mock' && mode !== 'api') throw new Error('VITE_DATA_MODE must be "mock" or "api".')
  return {
    // Console data only. Authentication is always real.
    dataMode: mode,
    // Same rules as the mobile app: an HTTPS project origin and a public sb_publishable_ key only.
    supabaseUrl: cleanOrigin(values.VITE_SUPABASE_URL, ['https:']),
    supabasePublishableKey: key && key.startsWith('sb_publishable_') && !/YOUR_|REPLACE_/i.test(key) ? key : undefined,
    apiBaseUrl: cleanOrigin(values.VITE_API_BASE_URL, ['http:', 'https:']),
  }
}

export const env = parseEnvironment({
  VITE_SUPABASE_URL: import.meta.env.VITE_SUPABASE_URL,
  VITE_SUPABASE_PUBLISHABLE_KEY: import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY,
  VITE_API_BASE_URL: import.meta.env.VITE_API_BASE_URL,
  VITE_DATA_MODE: import.meta.env.VITE_DATA_MODE,
})
