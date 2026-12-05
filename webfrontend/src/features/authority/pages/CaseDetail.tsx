import { AlertTriangle, ArrowLeft, EyeOff, Globe2, Languages, Mail, MapIcon, Sparkles, UserRound } from 'lucide-react'
import { type PropsWithChildren, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router-dom'

import { type AuthorityCase, isClosed } from '../../../services/authority/types'
import { ActionEntry } from '../components/ActionEntry'
import { ActionForm } from '../components/ActionForm'
import { AnalysisFailedBadge, OutsideAreaBadge, PriorityBadge, SeverityBadge, StatusBadge } from '../components/Badges'
import { ResourceState } from '../components/Notices'
import { caseLabel, shortCaseId } from '../caseId'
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

function Identity({ identity, outside }: { identity: AuthorityCase['identity']; outside: boolean }) {
  const { t } = useTranslation('console')
  if (outside) {
    return (
      <p className="m-0 flex items-start gap-2 text-ink-muted">
        <EyeOff className="mt-1 size-5 shrink-0" aria-hidden />
        <span>{t('scope.identityOutside')}</span>
      </p>
    )
  }
  if (identity?.state === 'shared') {
    return (
      <div className="flex flex-col gap-2 rounded-md border-2 border-navy p-4">
        {identity.name ? <p className="m-0 flex items-center gap-2 font-semibold"><UserRound className="size-5" aria-hidden />{identity.name}</p> : null}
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
  const actions = useResource(`history:${caseId}:${version}`, () => source.caseHistory(caseId))
  const entries = actions.data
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

// A mean of model confidence does not justify a percentage, so it is shown as a band (as in the mobile app).
const confidenceBand = (value: number | undefined) =>
  value === undefined ? 'unknown' : value >= 0.75 ? 'high' : value >= 0.5 ? 'moderate' : 'low'

// The analysis stopped, so there is no summary, type or severity, and the console never shows report text (c13).
// The officer judges from area, time and priority, and can use "Request more information": the reporter's app then
// shows that status. High priority here means a serious warning sign was found before the analysis stopped.
function FailedAnalysisGuide({ item }: { item: AuthorityCase }) {
  const { t } = useTranslation('console')
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-ink-muted">{t('case.analysisFailed')}</p>
      {item.priority === 'high' ? (
        <p className="m-0 flex items-start gap-2 rounded-md border-2 border-warning p-4 font-semibold text-warning">
          <AlertTriangle className="mt-0.5 size-5 shrink-0" aria-hidden />
          <span>{t('failedAnalysis.urgent')}</span>
        </p>
      ) : null}
      <ul className="m-0 flex list-disc flex-col gap-1 pl-5">
        <li>{t('failedAnalysis.howToJudge')}</li>
        <li>{t('failedAnalysis.noDismiss')}</li>
        <li>{t('failedAnalysis.many')}</li>
      </ul>
    </div>
  )
}

function Summary({ item }: { item: AuthorityCase }) {
  const { t, i18n } = useTranslation('console')
  const format = useFormat()
  if (item.analysis === 'failed') return <FailedAnalysisGuide item={item} />
  if (!item.summary) return <p className="m-0 text-ink-muted">{t('case.noSummary')}</p>
  const text = format.caseText(item)
  // The analysis writes English only. Say so rather than leave a Sinhala or Tamil page silently in English.
  const englishOnly = i18n.language !== 'en' && text.summary === item.summary
  return (
    <>
      <p className="m-0 inline-flex items-center gap-2 self-start rounded-full bg-mint-light px-3 py-0.5 text-sm font-semibold text-navy">
        <Sparkles className="size-4" aria-hidden />
        {t('case.estimate')}
      </p>
      {englishOnly ? (
        <p className="m-0 flex items-start gap-2 text-sm text-ink-muted">
          <Languages className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>{t('case.englishOnly')}</span>
        </p>
      ) : null}
      <p className="m-0" lang={englishOnly ? 'en' : undefined}>{text.summary}</p>
    </>
  )
}

// `embedded`: opened inside the hotspot map's panel, which has its own way back, so the page's back links are hidden.
export function CaseDetail({ caseId, onRecorded, embedded = false }: { caseId: string; onRecorded: () => void; embedded?: boolean }) {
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
    <article aria-label={t('case.name', { id: item ? caseLabel(item) : shortCaseId(caseId) })} className="flex min-w-0 flex-col gap-5">
      {embedded ? null : (
        <Link to="/console/cases" className="inline-flex min-h-12 items-center gap-2 self-start font-semibold text-navy underline lg:hidden">
          <ArrowLeft className="size-5" aria-hidden />
          {t('case.back')}
        </Link>
      )}
      {backToMap && !embedded ? (
        <Link to={backToMap} className="inline-flex min-h-12 items-center gap-2 self-start font-semibold text-navy underline">
          <MapIcon className="size-5" aria-hidden />
          {t('case.backToMap')}
        </Link>
      ) : null}
      <ResourceState resource={resource} />
      {item ? (
        <div className="flex flex-col gap-5 rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
          <div className="flex flex-col gap-3">
            <h3 ref={heading} tabIndex={-1} className="font-display text-2xl">{t('case.name', { id: caseLabel(item) })}</h3>
            <div className="flex flex-wrap gap-2">
              <StatusBadge status={item.status} />
              <PriorityBadge priority={item.priority} />
              <SeverityBadge severity={item.severity} />
              <AnalysisFailedBadge analysis={item.analysis} />
              <OutsideAreaBadge inJurisdiction={item.inJurisdiction} />
            </div>
          </div>

          {item.reason || item.redFlags?.length ? (
          <div className="flex flex-col gap-3">
            {item.reason ? <p className="m-0 font-semibold">{t('queue.escalated', { reason: t(`reasons.${item.reason}.short`) })}</p> : null}
            {item.redFlags?.length ? (
              <div className="flex flex-col gap-2 rounded-md border-2 border-warning p-4">
                <p className="m-0 flex items-center gap-2 font-semibold text-warning">
                  <AlertTriangle className="size-5 shrink-0" aria-hidden />
                  {t('case.redFlags')}
                </p>
                <ul className="m-0 flex list-disc flex-col gap-1 pl-5">
                  {item.redFlags.map((flag) => <li key={flag}>{t(`redFlags.${flag}`)}</li>)}
                </ul>
              </div>
            ) : null}
          </div>
          ) : null}

          <Section title={t('case.summaryTitle')}>
            <Summary item={item} />
          </Section>

          <Section title={t('case.detailsTitle')}>
            <dl className="m-0 grid gap-4 sm:grid-cols-2">
              <Fact label={t('case.type')}>{item.incidentType ? t(`incidentTypes.${item.incidentType}`) : t('notProvided')}</Fact>
              <Fact label={t('case.severity')}>{t(`severity.${item.severity ?? 'unknown'}`)}</Fact>
              <Fact label={t('case.confidence')}>{t(`confidence.${confidenceBand(item.confidence)}`)}</Fact>
              <Fact label={t('case.subject')}>{item.subject ? t(`subjects.${item.subject}`) : t('notProvided')}</Fact>
              <Fact label={t('case.area')}>
                {format.area(item.area, item.region)}
                {item.area?.kind === 'coarse_point' && item.area.centre && !embedded ? (
                  <Link to={`/console/map?pin=${encodeURIComponent(item.area.gridId)}&case=${encodeURIComponent(item.id)}`}
                    className="ml-2 inline-flex items-center gap-1 font-semibold text-navy underline">
                    <MapIcon className="size-4" aria-hidden />
                    {t('case.showOnMap')}
                  </Link>
                ) : null}
              </Fact>
              <Fact label={t('case.when')}>{format.when(item)}</Fact>
              <Fact label={t('case.received')}>{format.timestamp(item.receivedAt)}</Fact>
            </dl>
            {item.missingDetails?.length ? (
              <div className="flex flex-col gap-1">
                <p className="m-0 text-sm text-ink-muted">{t('case.missing')}</p>
                <ul className="m-0 flex list-disc flex-col gap-1 pl-5">
                  {item.missingDetails.map((detail) => <li key={detail}>{t(`missingDetails.${detail}`)}</li>)}
                </ul>
              </div>
            ) : null}
          </Section>

          <Section title={t('identity.title')}>
            <Identity identity={item.identity} outside={item.inJurisdiction === false} />
          </Section>

          <Section title={t('action.title')}>
            {item.inJurisdiction === false ? (
              <p className="m-0 flex items-start gap-2 text-ink-muted">
                <Globe2 className="mt-1 size-5 shrink-0" aria-hidden />
                <span>{t('scope.viewOnly', { region: format.region(item.region) })}</span>
              </p>
            ) : (
              <>
                {isClosed(item.status)
                  ? <p className="m-0 text-ink-muted">{t('action.closed')}</p>
                  : null}
                {/* Stays mounted after a closing action so its confirmation message remains visible. */}
                <ActionForm
                  target={item}
                  closed={isClosed(item.status)}
                  onRecorded={() => { setRecorded((count) => count + 1); resource.reload(); onRecorded() }}
                />
              </>
            )}
          </Section>

          <History caseId={item.id} version={recorded} />
        </div>
      ) : null}
    </article>
  )
}
