import { CheckCircle2 } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { type AuthorityCase, MAX_REASON_LENGTH, type OfficerDecision, officerDecisions } from '../../../services/authority/types'
import { Button } from '../../../shared/components/Button'
import { caseLabel } from '../caseId'
import { useConsole } from '../consoleContext'
import { submitErrorKey } from '../errors'
import { useSessionGuard } from '../hooks/useSessionGuard'
import { decisionIcons } from '../decisionIcons'

type Step = 'edit' | 'review'
type Outcome = 'stored' | 'sample'

interface ActionFormProps {
  target: AuthorityCase
  closed: boolean
  onRecorded: () => void
}

// Two steps, because a log entry cannot be edited afterwards. The reason lives only in this component's state:
// it is never put in storage or a URL.
export function ActionForm({ target, closed, onRecorded }: ActionFormProps) {
  const { t } = useTranslation('console')
  const { source } = useConsole()
  const guard = useSessionGuard()
  const reasonId = useId()
  const [decision, setDecision] = useState<OfficerDecision | undefined>()
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState<{ decision?: boolean; reason?: boolean }>({})
  const [step, setStep] = useState<Step>('edit')
  const [pending, setPending] = useState(false)
  const [failure, setFailure] = useState<string | undefined>()
  const [outcome, setOutcome] = useState<Outcome | undefined>()
  // Made when the officer reviews an action and kept for retries of that same action, so the server can
  // tell a repeat from a new action. Editing the action and reviewing again makes a new one.
  const [idempotencyKey, setIdempotencyKey] = useState('')
  const submitting = useRef(false)
  const reviewHeading = useRef<HTMLParagraphElement>(null)
  const success = useRef<HTMLDivElement>(null)

  useEffect(() => { if (step === 'review') reviewHeading.current?.focus() }, [step])
  useEffect(() => { if (outcome) success.current?.focus() }, [outcome])

  const review = (event: FormEvent) => {
    event.preventDefault()
    const next = { decision: !decision, reason: !reason.trim() }
    setErrors(next)
    if (next.decision || next.reason) return
    setOutcome(undefined)
    setFailure(undefined)
    setIdempotencyKey(crypto.randomUUID())
    setStep('review')
  }

  const record = async () => {
    if (!decision || submitting.current) return
    submitting.current = true
    setPending(true)
    setFailure(undefined)
    try {
      const result = await source.recordAction(target, { decision, reason: reason.trim(), idempotencyKey })
      setOutcome(result.stored ? 'stored' : 'sample')
      setDecision(undefined)
      setReason('')
      setStep('edit')
      onRecorded()
    } catch (error) {
      // The reason is kept so nothing has to be typed again.
      if (!guard(error)) setFailure(submitErrorKey(error))
    } finally {
      submitting.current = false
      setPending(false)
    }
  }

  const confirmation = outcome ? (
    <div ref={success} tabIndex={-1} role="status" className="flex gap-3 rounded-md border-2 border-success bg-surface px-4 py-3">
      <CheckCircle2 className="mt-1 size-5 shrink-0 text-success" aria-hidden />
      <p className="m-0">
        {t(`action.outcome.${outcome}`)}{' '}
        <Link to="/console/actions" className="font-semibold text-navy underline">{t('action.viewLog')}</Link>
      </p>
    </div>
  ) : null

  // The confirmation keeps one place in the tree. Otherwise it would be re-created, losing focus, when the
  // reloaded case turns out to be closed and the form disappears.
  const layout = (body: ReactNode) => (
    <div className="flex flex-col gap-4">
      {confirmation}
      {body}
    </div>
  )

  if (closed) return layout(null)

  if (step === 'review' && decision) {
    return layout(
      <div className="flex flex-col gap-4 rounded-md border-2 border-navy p-4">
        <p ref={reviewHeading} tabIndex={-1} className="m-0 text-lg font-bold">
          {t('action.reviewTitle', { id: caseLabel(target) })}
        </p>
        <dl className="m-0 flex flex-col gap-3">
          <div>
            <dt className="text-sm text-ink-muted">{t('action.chosen')}</dt>
            <dd className="m-0 font-semibold">{t(`decisions.${decision}.label`)}</dd>
          </div>
          <div>
            <dt className="text-sm text-ink-muted">{t('action.reason')}</dt>
            <dd className="m-0 whitespace-pre-wrap break-words">{reason.trim()}</dd>
          </div>
        </dl>
        <p className="m-0 text-sm text-ink-muted">{t('action.permanent')}</p>
        {failure ? <p role="alert" className="m-0 rounded-md bg-danger/10 px-4 py-3 font-medium text-danger">{t(failure)}</p> : null}
        <div className="flex flex-wrap gap-3">
          <Button onClick={() => { void record() }} loading={pending}>{t('action.record')}</Button>
          <Button variant="secondary" disabled={pending} onClick={() => { setStep('edit') }}>{t('action.backToEdit')}</Button>
        </div>
      </div>
    )
  }

  return layout(
    <form onSubmit={review} noValidate className="flex flex-col gap-4">
      <fieldset className="m-0 flex flex-col gap-2 border-0 p-0" aria-describedby={errors.decision ? `${reasonId}-decision-error` : undefined}>
        <legend className="mb-2 p-0 font-semibold">{t('action.choose')}</legend>
        {officerDecisions.map((option) => {
          const Icon = decisionIcons[option]
          return (
            <label
              key={option}
              className={`flex cursor-pointer gap-3 rounded-md border-2 p-3 hover:bg-mint-soft ${
                decision === option ? 'border-navy bg-mint-light' : 'border-line'
              }`}
            >
              <input
                type="radio"
                name={`${reasonId}-decision`}
                value={option}
                checked={decision === option}
                onChange={() => { setDecision(option); setErrors((current) => ({ ...current, decision: false })) }}
                aria-labelledby={`${reasonId}-${option}-label`}
                aria-describedby={option === 'request_info' ? `${reasonId}-${option}-hint` : undefined}
                className="mt-1.5 size-4 shrink-0 accent-navy"
              />
              <Icon className="mt-1 size-5 shrink-0 text-navy" aria-hidden />
              <span>
                <span id={`${reasonId}-${option}-label`} className="block font-semibold">{t(`decisions.${option}.label`)}</span>
                {/* Only "request more information" needs a word of explanation: it does not message the reporter. */}
                {option === 'request_info'
                  ? <span id={`${reasonId}-${option}-hint`} className="block text-sm text-ink-muted">{t('decisions.request_info.hint')}</span>
                  : null}
              </span>
            </label>
          )
        })}
        {errors.decision ? <p id={`${reasonId}-decision-error`} role="alert" className="m-0 text-sm font-medium text-danger">{t('action.decisionRequired')}</p> : null}
      </fieldset>

      <div className="flex flex-col gap-1.5">
        <label htmlFor={reasonId} className="font-semibold">{t('action.reasonLabel')}</label>
        <textarea
          id={reasonId}
          value={reason}
          onChange={(event) => { setReason(event.target.value); setErrors((current) => ({ ...current, reason: false })) }}
          rows={4}
          maxLength={MAX_REASON_LENGTH}
          required
          aria-invalid={errors.reason || undefined}
          aria-describedby={`${reasonId}-hint${errors.reason ? ` ${reasonId}-error` : ''}`}
          className={`w-full rounded-md border bg-surface px-4 py-3 font-[inherit] text-base text-ink ${
            errors.reason ? 'border-2 border-danger' : 'border-ink-muted/60 hover:border-navy'
          }`}
        />
        <div className="flex flex-wrap justify-between gap-2 text-sm text-ink-muted">
          <p id={`${reasonId}-hint`} className="m-0">{t('action.reasonHint')}</p>
          <p className="m-0" aria-hidden>{reason.length}/{MAX_REASON_LENGTH}</p>
        </div>
        {errors.reason ? <p id={`${reasonId}-error`} role="alert" className="m-0 text-sm font-medium text-danger">{t('action.reasonRequired')}</p> : null}
      </div>

      <Button type="submit" className="self-start">{t('action.review')}</Button>
    </form>
  )
}
