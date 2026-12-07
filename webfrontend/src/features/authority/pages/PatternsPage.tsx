import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'

import { ApiRequestError } from '../../../services/api/client'
import { actPattern, getPattern, listPatterns, type ActionInput, type PatternAction } from '../../../services/authority/patterns'
import { useResource } from '../hooks/useResource'
import { useSessionGuard } from '../hooks/useSessionGuard'

function PatternReview({ id, changed }: { id: string; changed: () => void }) {
  const { t } = useTranslation('console')
  const [cursors, setCursors] = useState<(string | undefined)[]>([undefined])
  const cursor = cursors[cursors.length - 1]
  const item = useResource(`pattern:${id}:${cursor ?? ''}`, () => getPattern(id, cursor))
  const guard = useSessionGuard()
  const [action, setAction] = useState<PatternAction>('confirm')
  const [reason, setReason] = useState('')
  const [report, setReport] = useState('')
  const [target, setTarget] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const [conflict, setConflict] = useState(false)
  const pending = useRef<{ digest: string; key: string } | null>(null)
  const alive = useRef(true)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  const data = item.data
  const reportAction = ['exclude_report', 'restore_report', 'same_event', 'separate_event'].includes(action)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!data || busy) return
    const input: ActionInput = { action, reason: reason.trim(), signature: data.signature,
      ...(reportAction ? { report_id: report } : {}), ...(action === 'same_event' ? { target_report_id: target } : {}) }
    const digest = JSON.stringify(input)
    if (pending.current?.digest !== digest) pending.current = { digest, key: crypto.randomUUID() }
    setBusy(true); setError(false); setConflict(false)
    try {
      await actPattern(id, input, pending.current.key)
      if (!alive.current) return
      pending.current = null
      setReason(''); setCursors([undefined]); item.reload(); changed()
    } catch (failure) {
      if (!alive.current || guard(failure)) return
      if (failure instanceof ApiRequestError && failure.status === 409) {
        pending.current = null; setConflict(true); item.reload(); changed()
      } else setError(true)
    } finally { if (alive.current) setBusy(false) }
  }

  if (item.error) return <p role="alert">{t('patterns.error')}</p>
  if (!data) return <p role="status">{t('patterns.loading')}</p>
  return <section className="flex flex-col gap-4 rounded-md border border-line bg-surface p-5">
    <h3 className="text-xl">{data.reference_code}</h3>
    <p>{t(`incidentTypes.${data.incident_type}`)} · {data.grid_id}</p>
    <p>{t('patterns.counts', { events: data.event_count, reports: data.report_count, dates: data.date_count })}</p>
    <p>{t(`patterns.states.${data.status}`)} · {t(`patterns.priorities.${data.priority}`)}</p>
    {!data.qualifies && <p role="status">{t('patterns.belowThreshold')}</p>}
    <p>{t('patterns.bucketNotice')}</p>
    <ol className="flex flex-col gap-3">
      {data.reports.map((entry) => <li key={entry.report_id} className="rounded-md border border-line p-3">
        <strong>{entry.reference_code}</strong> · {entry.incident_date} · {entry.time_period}
        <p>{entry.summary}</p>
        <p>{entry.eligible ? t('patterns.included') : t('patterns.excluded')}</p>
        {entry.case_id && <Link className="underline" to={`/console/cases/${entry.case_id}`}>{t('patterns.openCase')}</Link>}
      </li>)}
    </ol>
    <div className="flex gap-5">
      <button disabled={cursors.length === 1 || item.loading || busy} onClick={() => { setCursors(cursors.slice(0, -1)); setReport(''); setTarget('') }}>{t('patterns.previous')}</button>
      <button disabled={item.loading || busy || !data.reports_next_cursor} onClick={() => {
        if (data.reports_next_cursor) { setCursors([...cursors, data.reports_next_cursor]); setReport(''); setTarget('') }
      }}>{t('patterns.next')}</button>
    </div>
    <form onSubmit={(event) => { void submit(event) }} className="flex flex-col gap-3">
      <label>{t('patterns.action')}<select className="block w-full rounded border p-3" value={action}
        disabled={busy || item.loading} onChange={(event) => { setAction(event.target.value as PatternAction) }}>
        {(['confirm', 'dismiss', 'request_info', 'close', 'reopen', 'exclude_report', 'restore_report',
          'same_event', 'separate_event', 'raise_priority'] as const).map((value) =>
          <option key={value} value={value}>{t(`patterns.actions.${value}`)}</option>)}
      </select></label>
      {reportAction && <label>{t('patterns.report')}<select required value={report} disabled={busy}
        className="block w-full rounded border p-3" onChange={(event) => { setReport(event.target.value) }}>
        <option value="">—</option>{data.reports.map((entry) => <option value={entry.report_id} key={entry.report_id}>{entry.reference_code}</option>)}
      </select></label>}
      {action === 'same_event' && <label>{t('patterns.target')}<select required value={target} disabled={busy}
        className="block w-full rounded border p-3" onChange={(event) => { setTarget(event.target.value) }}>
        <option value="">—</option>{data.reports.filter((entry) => entry.report_id !== report).map((entry) =>
          <option value={entry.report_id} key={entry.report_id}>{entry.reference_code}</option>)}
      </select></label>}
      <label>{t('patterns.reason')}<textarea required maxLength={1000} value={reason} disabled={busy}
        className="block w-full rounded border p-3" onChange={(event) => { setReason(event.target.value) }} /></label>
      <button className="rounded-full bg-navy p-3 font-semibold text-white disabled:opacity-50"
        disabled={busy || item.loading || !reason.trim() || (action === 'confirm' && !data.qualifies)}>
        {t('patterns.record')}</button>
      {error && <p role="alert">{t('patterns.error')}</p>}
      {conflict && <p role="alert">{t('patterns.changed')}</p>}
    </form>
    <h4>{t('patterns.history')}</h4>
    <ul>{data.actions.map((entry, index) => <li key={`${entry.recorded_at}:${index}`}>
      {t(`patterns.actions.${entry.action}`)} · {entry.reason}
    </li>)}</ul>
  </section>
}

export function PatternsPage() {
  const { t } = useTranslation('console')
  const { patternId } = useParams()
  const [cursors, setCursors] = useState<(string | undefined)[]>([undefined])
  const cursor = cursors[cursors.length - 1]
  const queue = useResource(`patterns:${cursor ?? ''}`, () => listPatterns(cursor))
  return <div className="flex flex-col gap-4">
    <h2 className="text-2xl">{t('patterns.title')}</h2>
    <p>{t('patterns.description')}</p>
    <button type="button" className="self-start underline" onClick={queue.reload}>{t('patterns.refresh')}</button>
    {Boolean(queue.error) && <p role="alert">{t('patterns.error')}</p>}
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <section aria-label={t('patterns.title')}>
        {queue.loading && <p role="status">{t('patterns.loading')}</p>}
        {queue.data?.items.length === 0 && <p>{t('patterns.empty')}</p>}
        <ul className="flex flex-col gap-3">{queue.data?.items.map((entry) => <li key={entry.id}>
          <Link to={`/console/patterns/${entry.id}`} className="block rounded-md border border-line bg-surface p-4">
            <strong>{entry.reference_code}</strong> · {t(`incidentTypes.${entry.incident_type}`)}
            <p>{t('patterns.counts', { events: entry.event_count, reports: entry.report_count, dates: entry.date_count })}</p>
            {t(`patterns.states.${entry.status}`)}
          </Link></li>)}</ul>
        <div className="mt-4 flex gap-5">
          <button disabled={cursors.length === 1 || queue.loading} onClick={() => { setCursors(cursors.slice(0, -1)) }}>{t('patterns.previous')}</button>
          <button disabled={queue.loading || !queue.data?.next_cursor} onClick={() => {
            if (queue.data?.next_cursor) setCursors([...cursors, queue.data.next_cursor])
          }}>{t('patterns.next')}</button>
        </div>
      </section>
      {patternId && <PatternReview key={patternId} id={patternId} changed={queue.reload} />}
    </div>
  </div>
}
