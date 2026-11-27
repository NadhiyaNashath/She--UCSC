import { Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Navigate, Outlet, useLocation } from 'react-router-dom'

import { useAuth } from './authContext'

// UI guard only: every authority endpoint also requires an officer token on the backend.
export function RequireOfficer() {
  const { t } = useTranslation()
  const { status, officer } = useAuth()
  const { pathname } = useLocation()
  if (status === 'loading') {
    return (
      <div className="grid place-items-center py-24" role="status">
        <Loader2 className="size-8 animate-spin text-navy" aria-hidden />
        <span className="sr-only">{t('loading')}</span>
      </div>
    )
  }
  if (!officer) return <Navigate to="/login" replace state={{ from: pathname }} />
  return <Outlet />
}
