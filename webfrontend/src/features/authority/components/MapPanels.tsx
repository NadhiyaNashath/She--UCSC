// The panel beside the hotspot map, one view per level: the provinces, one province's cases, the cases at one pin,
// one report area, and an opened case. Everything the map shows can be reached from here with a keyboard.
import { ArrowLeft, ChevronRight } from 'lucide-react'
import type { PropsWithChildren, ReactNode, Ref } from 'react'
import { useTranslation } from 'react-i18next'

import type { AuthorityCase, HotspotArea } from '../../../services/authority/types'
import { caseLabel } from '../caseId'
import { useFormat } from '../format'
import type { ProvinceGroup } from '../hotspotAreas'
import { areaIssues } from '../issueTypes'
import { CaseDetail } from '../pages/CaseDetail'
import { sortQueue } from '../queue'
import { OutsideAreaBadge, PriorityBadge, SeverityBadge, StatusBadge } from './Badges'

function Panel({ title, subtitle, headingRef, children }: PropsWithChildren<{
  title: string
  subtitle?: ReactNode
  headingRef: Ref<HTMLHeadingElement>
}>) {
  return (
    <section aria-label={title} className="flex min-w-0 flex-col gap-4">
      <div>
        <h3 ref={headingRef} tabIndex={-1} className="m-0 scroll-mt-24 text-xl font-bold break-words">{title}</h3>
        {subtitle ? <p className="m-0 text-ink-muted">{subtitle}</p> : null}
      </div>
      {children}
    </section>
  )
}

const list = 'm-0 flex list-none flex-col gap-2 p-0'
const row = 'flex w-full flex-col gap-1.5 rounded-md border border-line bg-surface p-3 text-left text-ink hover:border-navy hover:bg-mint-soft'

export function ProvinceList({ groups, headingRef, onOpen }: {
  groups: ProvinceGroup[]
  headingRef: Ref<HTMLHeadingElement>
  onOpen: (region: string) => void
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  return (
    <Panel title={t('map.provinces')} headingRef={headingRef}>
      {groups.length ? (
        <ul className={list}>
          {groups.map((group) => (
            <li key={group.region}>
              <button type="button" className={`${row} flex-row items-center`} onClick={() => { onOpen(group.region) }}>
                <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-navy font-bold text-white">
                  {group.cases.length}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{format.region(group.region)}</span>
                  <span className="block text-sm text-ink-muted">{t('map.caseCount', { count: group.cases.length })}</span>
                </span>
                <OutsideAreaBadge inJurisdiction={group.cases.every((item) => item.inJurisdiction === false) ? false : undefined} />
                <ChevronRight className="size-5 shrink-0 text-navy" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : <p className="m-0 text-ink-muted">{t('map.noCases')}</p>}
    </Panel>
  )
}

// Cases one by one. Selecting a case opens it in this panel, where it can be decided in the officer's own area.
export function CaseRows({ cases, onOpen }: { cases: AuthorityCase[]; onOpen: (id: string) => void }) {
  const { t } = useTranslation('console')
  const format = useFormat()
  if (!cases.length) return <p className="m-0 text-ink-muted">{t('map.noCases')}</p>
  return (
    <ul className={list}>
      {sortQueue(cases).map((item) => (
        <li key={item.id}>
          <button type="button" className={row} onClick={() => { onOpen(item.id) }}>
            <span className="flex items-center justify-between gap-2 font-semibold">
              {t('case.name', { id: caseLabel(item) })}
              <ChevronRight className="size-4 shrink-0 text-navy" aria-hidden />
            </span>
            <span className="flex flex-wrap gap-1.5">
              <StatusBadge status={item.status} />
              <PriorityBadge priority={item.priority} />
              <SeverityBadge severity={item.severity} />
              <OutsideAreaBadge inJurisdiction={item.inJurisdiction} />
            </span>
            <span className="text-sm">
              {[item.incidentType ? t(`incidentTypes.${item.incidentType}`) : t('queue.noType'),
                format.area(item.area, item.region), format.when(item)].join(' · ')}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

export function ProvincePanel({ group, headingRef, onCase }: {
  group: ProvinceGroup
  headingRef: Ref<HTMLHeadingElement>
  onCase: (id: string) => void
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  return (
    <Panel title={format.region(group.region)} subtitle={t('map.caseCount', { count: group.cases.length })} headingRef={headingRef}>
      {group.pins.length ? <p className="m-0 text-sm text-ink-muted">{t('map.pickPin')}</p> : null}
      <CaseRows cases={group.cases} onOpen={onCase} />
    </Panel>
  )
}

export function PinPanel({ region, cases, headingRef, onCase }: {
  region: string
  cases: AuthorityCase[]
  headingRef: Ref<HTMLHeadingElement>
  onCase: (id: string) => void
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  return (
    <Panel title={t('map.caseCount', { count: cases.length })} subtitle={t('area.near', { region: format.region(region) })}
      headingRef={headingRef}>
      <CaseRows cases={cases} onOpen={onCase} />
    </Panel>
  )
}

export function AreaPanel({ area, windowDays, cases, headingRef, onCase }: {
  area: HotspotArea
  windowDays?: number
  cases: AuthorityCase[]
  headingRef: Ref<HTMLHeadingElement>
  onCase: (id: string) => void
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  const issues = areaIssues(area)
  return (
    <Panel title={t('map.legendArea')} headingRef={headingRef}
      subtitle={`${format.region(area.region)} · ${windowDays
        ? t('map.reportCountDays', { count: area.reportCount, days: windowDays })
        : t('map.reportCount', { count: area.reportCount })}`}>
      {issues.length ? (
        <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
          {issues.map(({ key, icon: Icon, color, labelKey }) => (
            <li key={key} className="inline-flex items-center gap-1.5 rounded-full bg-navy-soft px-3 py-0.5 text-sm font-semibold text-navy">
              <Icon className="size-4 shrink-0" style={{ color }} aria-hidden />
              {t(labelKey)}
            </li>
          ))}
        </ul>
      ) : null}
      <h4 className="m-0 text-base font-bold text-navy">{t('map.casesHere', { count: cases.length })}</h4>
      <CaseRows cases={cases} onOpen={onCase} />
    </Panel>
  )
}

// An opened case, with the same decision form as the queue. Outside the officer's own area it is read-only.
export function CasePanel({ caseId, onBack, onRecorded }: { caseId: string; onBack: () => void; onRecorded: () => void }) {
  const { t } = useTranslation('console')
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <button type="button" onClick={onBack} className="inline-flex min-h-12 items-center gap-2 self-start font-semibold text-navy underline">
        <ArrowLeft className="size-5" aria-hidden />
        {t('map.backToList')}
      </button>
      <CaseDetail key={caseId} caseId={caseId} onRecorded={onRecorded} embedded />
    </div>
  )
}
