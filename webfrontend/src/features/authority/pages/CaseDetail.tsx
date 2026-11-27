import { ArrowLeft, EyeOff, Lock, Mail, MapIcon, Sparkles, UserRound } from 'lucide-react'
import { type PropsWithChildren, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router-dom'

import { type AuthorityCase, isClosed } from '../../../services/authority/types'
import { ActionEntry } from '../components/ActionEntry'
import { ActionForm } from '../components/ActionForm'
import { SeverityBadge, StatusBadge } from '../components/Badges'
import { ResourceState } from '../components/Notices'
import { useConsole } from '../consoleContext'
import { useFormat } from '../format'
import { useResource } from '../hooks/useResource'

function Section({ title, children }: PropsWithChildren<{ title: string }>) {
  return (
    <section className="flex flex-col gap-2 border-t border-line pt-5">
      <h4 className="m-0 text-lg font-bold text-navy">{title}</h4>
      {children}
    </section>
  )
}

function Fact({ label, children }: PropsWithChildren<{ label: string }>) {
  return (
    <div>
      <dt className="text-sm text-ink-muted">{label}</dt>
      <dd className="m-0 font-semibold break-words">{children}</dd>
    </div>
  )
}

function Identity({ identity }: { identity: AuthorityCase['identity'] }) {
  const { t } = useTranslation('console')
  if (identity?.state === 'shared') {
    return (
      <div className="flex flex-col gap-2 rounded-md border-2 border-navy p-4">
        <p className="m-0 flex items-center gap-2 font-semibold"><UserRound className="size-5" aria-hidden />{identity.name}</p>
        <p className="m-0 flex items-center gap-2 break-all"><Mail className="size-5 shrink-0" aria-hidden />{identity.email}</p>
        <p className="m-0 text-sm text-ink-muted">{t('identity.sharedNote')}</p>
      </div>
    )
  }
  return (
    <p className="m-0 flex items-start gap-2 text-ink-muted">
      <EyeOff className="mt-1 size-5 shrink-0" aria-hidden />
      <span>{identity ? t('identity.anonymous') : t('identity.notProvided')}</span>
    </p>
  )
}

function History({ caseId, version }: { caseId: string; version: number }) {
  const { t } = useTranslation('console')
  const { source } = useConsole()
  const actions = useResource(`history:${caseId}:${version}`, () => source.listActions())
  const entries = actions.data?.items.filter((item) => item.caseId === caseId)
  return (
    <Section title={t('case.history')}>
      <ResourceState resource={actions} />
      {entries && !entries.length ? <p className="m-0 text-ink-muted">{t('case.noHistory')}</p> : null}
      {entries?.length ? (
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {entries.map((entry) => <ActionEntry key={entry.id} entry={entry} />)}
        </ul>
      ) : null}
    </Section>
  )
}

export function CaseDetail({ caseId, onRecorded }: { caseId: string; onRecorded: () => void }) {
  const { t } = useTranslation('console')
  const { source } = useConsole()
  const format = useFormat()
  // Set when the case was opened from the hotspot map, to return to the same cell.
  const from = (useLocation().state as { backToMap?: unknown } | null)?.backToMap
  const backToMap = typeof from === 'string' && from.startsWith('/console/map') ? from : undefined
  const resource = useResource(`case:${caseId}`, () => source.getCase(caseId))
  const heading = useRef<HTMLHeadingElement>(null)
  const item = resource.data
  const loaded = Boolean(item)

  useEffect(() => { if (loaded) heading.current?.focus({ preventScroll: true }) }, [loaded])

  // Counts actions recorded in this view, so the history reloads even when the status does not change.
  const [recorded, setRecorded] = useState(0)

  return (
    <article aria-label={t('case.name', { id: caseId })} className="flex min-w-0 flex-col gap-5">
      <Link to="/console/cases" className="inline-flex min-h-12 items-center gap-2 self-start font-semibold text-navy underline lg:hidden">
        <ArrowLeft className="size-5" aria-hidden />
        {t('case.back')}
      </Link>
      {backToMap ? (
        <Link to={backToMap} className="inline-flex min-h-12 items-center gap-2 self-start font-semibold text-navy underline">
          <MapIcon className="size-5" aria-hidden />
          {t('case.backToMap')}
        </Link>
      ) : null}
      <ResourceState resource={resource} />
      {item ? (
        <div className="flex flex-col gap-5 rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
          <div className="flex flex-col gap-3">
            <h3 ref={heading} tabIndex={-1} className="font-display text-2xl">{t('case.name', { id: item.id })}</h3>
            <div className="flex flex-wrap gap-2">
              <StatusBadge status={item.status} />
              <SeverityBadge severity={item.severity} />
            </div>
          </div>

          <Section title={t('case.escalationTitle')}>
            {item.escalationReasons?.length ? (
              <ul className="m-0 flex list-disc flex-col gap-1 pl-5">
                {item.escalationReasons.map((reason) => <li key={reason}>{t(`escalation.${reason}.long`)}</li>)}
              </ul>
            ) : <p className="m-0 text-ink-muted">{t('notProvided')}</p>}
          </Section>

          <Section title={t('case.summaryTitle')}>
            <p className="m-0 inline-flex items-center gap-2 self-start rounded-full bg-mint-light px-3 py-0.5 text-sm font-semibold text-navy">
              <Sparkles className="size-4" aria-hidden />
              {t('case.estimate')}
            </p>
            <p className="m-0">{format.caseText(item).summary}</p>
          </Section>

          <Section title={t('case.evidenceTitle')}>
            <p className={`m-0 ${item.evidenceNote ? '' : 'text-ink-muted'}`}>{format.caseText(item).evidenceNote ?? t('notProvided')}</p>
          </Section>

          <Section title={t('case.detailsTitle')}>
            <dl className="m-0 grid gap-4 sm:grid-cols-2">
              <Fact label={t('case.type')}>{item.incidentType ? t(`incidentTypes.${item.incidentType}`) : t('notProvided')}</Fact>
              <Fact label={t('case.severity')}>{t(`severity.${item.severity ?? 'unknown'}`)}</Fact>
              <Fact label={t('case.area')}>{format.area(item.area)}</Fact>
              <Fact label={t('case.when')}>{format.when(item)}</Fact>
              <Fact label={t('case.language')}>{item.language ? t(`languages.${item.language}`) : t('notProvided')}</Fact>
              <Fact label={t('case.received')}>{format.timestamp(item.receivedAt)}</Fact>
            </dl>
            {(item.severity ?? 'unknown') === 'unknown' ? <p className="m-0 text-sm text-ink-muted">{t('case.unknownSeverity')}</p> : null}
          </Section>

          <Section title={t('identity.title')}>
            <Identity identity={item.identity} />
          </Section>

          <p className="m-0 flex items-start gap-2 text-sm text-ink-muted">
            <Lock className="mt-1 size-4 shrink-0" aria-hidden />
            <span>{t('case.withheld')}</span>
          </p>

          <Section title={t('action.title')}>
            {isClosed(item.status)
              ? <p className="m-0 text-ink-muted">{t('action.closed')}</p>
              : null}
            {/* Stays mounted after a closing action so its confirmation message remains visible. */}
            <ActionForm
              target={item}
              closed={isClosed(item.status)}
              onRecorded={() => { setRecorded((count) => count + 1); resource.reload(); onRecorded() }}
            />
          </Section>

          <History caseId={item.id} version={recorded} />
        </div>
      ) : null}
    </article>
  )
}
