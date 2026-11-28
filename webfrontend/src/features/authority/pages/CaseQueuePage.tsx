import { ChevronRight, MousePointerClick } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'

import type { AuthorityCase } from '../../../services/authority/types'
import { OutsideAreaBadge, PriorityBadge, SeverityBadge, StatusBadge } from '../components/Badges'
import { ResourceState, TruncatedNotice } from '../components/Notices'
import { ScopeSwitch } from '../components/ScopeSwitch'
import { caseLabel } from '../caseId'
import { useConsole } from '../consoleContext'
import { useFormat } from '../format'
import { useResource } from '../hooks/useResource'
import { type QueueFilter, matchesFilter, queueFilters, sortQueue } from '../queue'
import { CaseDetail } from './CaseDetail'

function QueueItem({ item, selected }: { item: AuthorityCase; selected: boolean }) {
  const { t } = useTranslation('console')
  const format = useFormat()
  return (
    <li>
      <Link
        to={`/console/cases/${encodeURIComponent(item.id)}`}
        aria-current={selected ? 'true' : undefined}
        className={`flex flex-col gap-2 rounded-md border bg-surface p-4 text-ink shadow-card hover:bg-mint-soft ${
          selected ? 'border-2 border-navy bg-mint-soft' : 'border-line'
        }`}
      >
        <span className="flex items-center justify-between gap-3">
          <span className="font-bold">{t('case.name', { id: caseLabel(item) })}</span>
          <ChevronRight className="size-5 shrink-0 text-navy" aria-hidden />
        </span>
        <span className="flex flex-wrap gap-2">
          <StatusBadge status={item.status} />
          <PriorityBadge priority={item.priority} />
          <SeverityBadge severity={item.severity} />
          <OutsideAreaBadge inJurisdiction={item.inJurisdiction} />
        </span>
        <span>{item.incidentType ? t(`incidentTypes.${item.incidentType}`) : t('queue.noType')}</span>
        {item.reason ? (
          <span className="text-sm text-ink-muted">{t('queue.escalated', { reason: t(`reasons.${item.reason}.short`) })}</span>
        ) : null}
        {item.area || item.receivedAt ? (
          <span className="text-sm text-ink-muted">
            {[item.area ? format.area(item.area) : undefined,
              item.receivedAt ? t('queue.received', { time: format.timestamp(item.receivedAt) }) : undefined]
              .filter(Boolean).join(' · ')}
          </span>
        ) : null}
      </Link>
    </li>
  )
}

export function CaseQueuePage() {
  const { t } = useTranslation('console')
  const { source, scope } = useConsole()
  const { caseId } = useParams()
  const [filter, setFilter] = useState<QueueFilter>('review')
  const cases = useResource(`cases:${scope}`, () => source.listCases(scope))
  const all = cases.data?.items ?? []
  const visible = sortQueue(all.filter((item) => matchesFilter(item, filter)))

  return (
    <div className="flex flex-col gap-4">
      <h2 className="text-2xl">{t('queue.title')}</h2>
      <ScopeSwitch />
      <TruncatedNotice show={cases.data?.truncated === true} />

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        {/* On small screens an open case replaces the list; from 1024px they sit side by side. */}
        <section aria-label={t('queue.listLabel')} className={`flex-col gap-4 ${caseId ? 'hidden lg:flex' : 'flex'}`}>
          <div role="group" aria-label={t('queue.filterLabel')} className="flex flex-wrap gap-2">
            {queueFilters.map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={filter === option}
                onClick={() => { setFilter(option) }}
                className={`min-h-12 rounded-full border-2 px-4 text-sm font-semibold ${
                  filter === option ? 'border-navy bg-mint-light text-navy' : 'border-line bg-surface text-ink-muted hover:border-navy'
                }`}
              >
                {t(`queue.filters.${option}`)}
                {cases.data ? ` (${all.filter((item) => matchesFilter(item, option)).length})` : ''}
              </button>
            ))}
          </div>

          <ResourceState resource={cases} />
          {cases.data ? (
            <>
              <p className="m-0 text-sm text-ink-muted">{t('queue.order')}</p>
              {visible.length ? (
                <ul className="m-0 flex list-none flex-col gap-3 p-0">
                  {visible.map((item) => <QueueItem key={item.id} item={item} selected={item.id === caseId} />)}
                </ul>
              ) : <p className="m-0 rounded-md border border-dashed border-ink-muted/60 p-4 text-ink-muted">{t('queue.empty')}</p>}
            </>
          ) : null}
        </section>

        {caseId ? (
          <CaseDetail key={caseId} caseId={caseId} onRecorded={cases.reload} />
        ) : (
          <div className="hidden flex-col items-center gap-3 rounded-lg border border-dashed border-ink-muted/60 p-10 text-center text-ink-muted lg:flex">
            <MousePointerClick className="size-8 text-navy" aria-hidden />
            <p className="m-0">{t('queue.selectPrompt')}</p>
          </div>
        )}
      </div>
    </div>
  )
}
