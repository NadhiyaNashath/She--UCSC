import { createContext, useContext } from 'react'

import type { CountryConfig } from '../../services/api/countries'
import type { AuthoritySource } from '../../services/authority/types'
import type { Resource } from './hooks/useResource'

export interface ConsoleContextValue {
  source: AuthoritySource
  country: Resource<CountryConfig>
}

export const ConsoleContext = createContext<ConsoleContextValue | undefined>(undefined)

export function useConsole(): ConsoleContextValue {
  const value = useContext(ConsoleContext)
  if (!value) throw new Error('useConsole must be used inside ConsoleLayout')
  return value
}
