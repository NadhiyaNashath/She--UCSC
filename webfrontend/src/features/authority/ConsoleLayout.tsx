import { ClipboardList, History, Map as MapIcon } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, Outlet } from 'react-router-dom'

import { getCountryConfig } from '../../services/api/countries'
import { createAuthoritySource } from '../../services/authority'
import type { ViewScope } from '../../services/authority/types'
import type { Officer } from '../../services/auth/officerAuth'
import { useAuth } from '../account/authContext'
import { ConsoleContext } from './consoleContext'
import { useResource } from './hooks/useResource'

const tabs = [
  { to: '/console/cases', key: 'tabs.queue', icon: ClipboardList },
  { to: '/console/map', key: 'tabs.map', icon: MapIcon },
  { to: '/console/actions', key: 'tabs.log', icon: History },
  { to: '/console/patterns', key: 'patterns.title', icon: ClipboardList },
] as const

function Console({ officer }: { officer: Officer }) {
  const { t } = useTranslation('console')
  const { t: ta } = useTranslation('account')
  // One source per signed-in officer: logging out discards it, including any sample actions.
  const [source] = useState(() => createAuthoritySource(officer.name))
  const country = useResource(`country:${officer.country}`, () => getCountryConfig(officer.country))
  const [scope, setScope] = useState<ViewScope>('mine')
  const value = useMemo(() => ({ source, country, scope, setScope }), [source, country, scope])

  return (
    <ConsoleContext.Provider value={value}>
      <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-8 sm:px-6">
        <h1 className="display-md">{ta('console.title')}</h1>

        <nav aria-label={t('tabs.label')} className="flex flex-wrap gap-2 border-b border-line pb-4">
          {tabs.map(({ to, key, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) => `inline-flex min-h-12 items-center gap-2 rounded-full border-2 px-5 font-semibold ${
                isActive ? 'border-navy bg-navy text-white' : 'border-transparent text-navy hover:bg-mint-soft'
              }`}
            >
              <Icon className="size-5" aria-hidden />
              {t(key)}
            </NavLink>
          ))}
        </nav>

        <Outlet />
      </div>
    </ConsoleContext.Provider>
  )
}

export function ConsoleLayout() {
  const { officer } = useAuth()
  if (!officer) return null
  return <Console key={officer.id} officer={officer} />
}
