import { LayoutDashboard, LogOut, UserRound } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'

import { useAuth } from '../../features/account/authContext'

import { BrandLogo } from '../components/Brand'
import { LanguageSwitcher } from '../components/LanguageSwitcher'

function SiteFooter() {
  const { t: tw } = useTranslation('web')
  return (
    <footer className="bg-navy text-screen">
      <div className="mx-auto flex max-w-6xl flex-col gap-3 px-4 py-10 text-sm text-on-navy-muted sm:px-6">
        <BrandLogo onDark />
        <p className="m-0 max-w-xl">{tw('footer.disclaimer')}</p>
      </div>
    </footer>
  )
}

const headerLink = 'inline-flex min-h-12 shrink-0 items-center gap-2 whitespace-nowrap rounded-full border-2 border-navy px-4 font-semibold text-navy hover:bg-mint-soft'

function AccountControls() {
  const { t } = useTranslation('account')
  const { status, officer, logOut } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  // Inside the console the link would lead where the officer already is.
  const inConsole = pathname === '/console' || pathname.startsWith('/console/')
  const [leaving, setLeaving] = useState(false)

  if (status === 'loading') return null
  if (!officer) {
    return (
      <Link to="/login" className={headerLink}>
        <UserRound className="hidden size-5 sm:block" aria-hidden />
        <span>{t('nav.login')}</span>
      </Link>
    )
  }
  const leave = async () => {
    setLeaving(true)
    try { await logOut() } finally { setLeaving(false) }
    void navigate('/', { replace: true })
  }
  return (
    <>
      {inConsole ? null : (
        <Link to="/console" className={headerLink}>
          <LayoutDashboard className="hidden size-5 sm:block" aria-hidden />
          <span>{t('nav.console')}</span>
        </Link>
      )}
      <button type="button" onClick={() => { void leave() }} disabled={leaving} className={`${headerLink} border-transparent`}>
        <LogOut className="hidden size-5 sm:block" aria-hidden />
        <span>{leaving ? t('account.loggingOut') : t('account.logout')}</span>
      </button>
    </>
  )
}

export function AppShell() {
  const { t: tw } = useTranslation('web')

  return (
    <div className="flex min-h-svh flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-full focus:bg-surface focus:px-5 focus:py-3 focus:font-semibold focus:text-navy"
      >
        {tw('skipToContent')}
      </a>

      <header className="sticky top-0 z-20 border-b border-line/70 bg-screen/85 backdrop-blur-md">
        <div className="mx-auto flex min-h-16 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-2 sm:px-6">
          <Link to="/" className="rounded-sm">
            <BrandLogo />
          </Link>
          <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
            <LanguageSwitcher />
            <AccountControls />
          </div>
        </div>
      </header>

      <main id="main" tabIndex={-1} className="flex-1">
        <Outlet />
      </main>

      <SiteFooter />
    </div>
  )
}
