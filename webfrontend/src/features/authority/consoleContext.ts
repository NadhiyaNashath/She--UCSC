import { createContext, useContext } from 'react'

import type { CountryConfig } from '../../services/api/countries'
import type { AuthoritySource, ViewScope } from '../../services/authority/types'
import type { Resource } from './hooks/useResource'

export interface ConsoleContextValue {
  source: AuthoritySource
  country: Resource<CountryConfig>
  // Own area (default) or the whole country, read-only. Shared by the queue and the map.
  scope: ViewScope
  setScope: (scope: ViewScope) => void
}

export const ConsoleContext = createContext<ConsoleContextValue | undefined>(undefined)

export function useConsole(): ConsoleContextValue {
  const value = useContext(ConsoleContext)
  if (!value) throw new Error('useConsole must be used inside ConsoleLayout')
  return value
}
