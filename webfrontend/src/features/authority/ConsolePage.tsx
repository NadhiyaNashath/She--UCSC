import { useTranslation } from 'react-i18next'

import { useAuth } from '../account/authContext'

// Placeholder home of the authority console. The case queue, hotspot map, actions and action log come next
// (see webfrontend/README.md).
export function ConsolePage() {
  const { t } = useTranslation('account')
  const { officer } = useAuth()
  if (!officer) return null
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-12 sm:px-6">
      <h1 className="display-lg">{t('console.title')}</h1>
      <p className="m-0 text-lg text-ink-muted">{t('account.signedInAs', { email: officer.email })}</p>
      <p className="m-0 text-ink-muted">{t('console.comingSoon')}</p>
    </div>
  )
}
