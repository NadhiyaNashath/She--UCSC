import { type FormEvent, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'

import { authErrorKey, toAuthError } from '../../services/auth/AuthError'
import { Button } from '../../shared/components/Button'
import { Field } from '../../shared/components/Field'
import { useAuth } from './authContext'

const EMAIL = /^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/

// Only same-app paths are accepted as a return target.
function returnTarget(state: unknown): string {
  const from = (state as { from?: unknown } | null)?.from
  return typeof from === 'string' && from.startsWith('/console') ? from : '/console'
}

export function LoginPage() {
  const { t } = useTranslation('account')
  const { status, officer, error: authError, logIn } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({})
  const [formError, setFormError] = useState<string | undefined>()
  const [pending, setPending] = useState(false)
  const submitting = useRef(false)
  const configurationError = authError?.kind === 'configuration'

  if (status === 'ready' && officer && !pending) return <Navigate to={returnTarget(location.state)} replace />

  // A restored session that was rejected (for example a traveller account) is explained once on this page.
  const errorKey = formError ?? (authError ? authErrorKey(authError) : undefined)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (pending || submitting.current || configurationError) return
    const next: typeof errors = {}
    if (!EMAIL.test(email.trim())) next.email = 'auth.errors.email'
    if (!password) next.password = 'auth.errors.passwordRequired'
    setErrors(next)
    setFormError(undefined)
    if (next.email || next.password) return

    setPending(true)
    submitting.current = true
    try {
      await logIn(email.trim(), password)
      setPassword('')
      void navigate(returnTarget(location.state), { replace: true })
    } catch (error) {
      setPassword('')
      setFormError(authErrorKey(toAuthError(error)))
      setPending(false)
    } finally {
      submitting.current = false
    }
  }

  return (
    <div className="mx-auto w-full max-w-lg px-4 py-12 sm:px-6 sm:py-16">
      <div className="flex flex-col gap-6 rounded-lg border border-line/70 bg-surface p-6 shadow-card sm:p-10">
        <div className="flex flex-col gap-3">
          <h1 className="display-lg">{t('auth.officerLoginTitle')}</h1>
          <p className="m-0 text-lg text-ink-muted">{t('auth.officerLoginSubtitle')}</p>
        </div>

        <form onSubmit={(event) => { void submit(event) }} noValidate className="flex flex-col gap-5">
          <Field
            label={t('auth.email')}
            type="email"
            autoComplete="username"
            value={email}
            onChange={(event) => { setEmail(event.target.value) }}
            error={errors.email ? t(errors.email) : undefined}
            disabled={pending}
          />
          <Field
            label={t('auth.password')}
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => { setPassword(event.target.value) }}
            error={errors.password ? t(errors.password) : undefined}
            disabled={pending}
          />
          {errorKey ? <p role="alert" className="m-0 rounded-lg bg-danger/10 px-4 py-3 font-medium text-danger">{t(errorKey)}</p> : null}
          <Button type="submit" variant="accent" loading={pending} disabled={configurationError}>
            {t('auth.loginSubmit')}
          </Button>
        </form>

        <p className="m-0 text-sm text-ink-muted">{t('auth.noSignup')}</p>
      </div>
    </div>
  )
}
