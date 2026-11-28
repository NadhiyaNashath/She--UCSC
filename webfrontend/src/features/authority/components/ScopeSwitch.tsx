import { Globe2, MapPinned } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import type { ViewScope } from '../../../services/authority/types'
import { useConsole } from '../consoleContext'

const options: { value: ViewScope; icon: typeof Globe2 }[] = [
  { value: 'mine', icon: MapPinned },
  { value: 'all', icon: Globe2 },
]

// Own area first; the whole country is a deliberate, read-only step out of it.
export function ScopeSwitch() {
  const { t } = useTranslation('console')
  const { scope, setScope, country } = useConsole()
  const countryName = country.data
    ? t(`countries.${country.data.code.toLowerCase()}`, { defaultValue: country.data.name })
    : t('scope.country')
  return (
    <div className="flex flex-col gap-2">
      <div role="group" aria-label={t('scope.label')} className="inline-flex flex-wrap gap-2 self-start">
        {options.map(({ value, icon: Icon }) => (
          <button
            key={value}
            type="button"
            aria-pressed={scope === value}
            onClick={() => { setScope(value) }}
            className={`inline-flex min-h-12 items-center gap-2 rounded-full border-2 px-4 text-sm font-semibold ${
              scope === value ? 'border-navy bg-navy text-white' : 'border-line bg-surface text-navy hover:border-navy'
            }`}
          >
            <Icon className="size-4" aria-hidden />
            {value === 'mine' ? t('scope.mine') : t('scope.all', { country: countryName })}
          </button>
        ))}
      </div>
      {scope === 'all' ? <p className="m-0 text-sm text-ink-muted">{t('scope.allNote')}</p> : null}
    </div>
  )
}
