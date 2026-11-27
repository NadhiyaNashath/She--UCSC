import { env } from '../../config/env'
import { createApiSource } from './apiSource'
import { createMockSource } from './mockSource'
import type { AuthoritySource } from './types'

// The one place that chooses sample or backend data. API mode never falls back to samples.
export function createAuthoritySource(officerName: string): AuthoritySource {
  return env.dataMode === 'api' ? createApiSource() : createMockSource(officerName)
}
