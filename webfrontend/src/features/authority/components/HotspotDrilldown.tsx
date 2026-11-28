// The levels of the hotspot map: regions, one region's areas, what was reported in one area, and a district total.
import { ChevronRight, Info, MapPin, Ruler } from 'lucide-react'
import type { PropsWithChildren, ReactNode, Ref } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import type { AuthorityCase, DistrictTotal, HotspotArea, Listing } from '../../../services/authority/types'
import { caseLabel } from '../caseId'
import { useFormat } from '../format'
import { useGroupSummary } from '../hooks/useGroupSummary'
import type { Resource } from '../hooks/useResource'
import { type CasePin, type RegionGroup, casesInArea, isPublished } from '../hotspotAreas'
import { areaIssues } from '../issueTypes'
import { sortQueue } from '../queue'
import { OutsideAreaBadge, PriorityBadge, SeverityBadge, StatusBadge } from './Badges'
import { ResourceState } from './Notices'

function Panel({ title, headingRef, children }: PropsWithChildren<{ title: string; headingRef: Ref<HTMLHeadingElement> }>) {
  return (
    <section aria-label={title} className="flex min-w-0 flex-col gap-4">
      <h3 ref={headingRef} tabIndex={-1} className="scroll-mt-24 text-lg font-bold break-words">{title}</h3>
      {children}
    </section>
  )
}

function DrillButton({ swatch, title, detail, onClick }: { swatch?: string; title: string; detail: ReactNode; onClick: () => void }) {
  return (
    <li>
      <button
        type="button"
        onClick={onClick}
        className="flex w-full items-center gap-3 rounded-md border border-line bg-surface p-4 text-left hover:border-navy hover:bg-mint-soft"
      >
        {swatch ? <span className={`size-6 shrink-0 rounded-full border-2 ${swatch}`} aria-hidden /> : null}
        <span className="min-w-0 flex-1">
          <span className="block font-semibold break-words">{title}</span>
          <span className="block text-sm text-ink-muted">{detail}</span>
        </span>
        <ChevronRight className="size-5 shrink-0 text-navy" aria-hidden />
      </button>
    </li>
  )
}

const list = 'm-0 flex list-none flex-col gap-2 p-0'

export function AreasPanel({ headingRef, groups, onRegion }: {
  headingRef: Ref<HTMLHeadingElement>
  groups: RegionGroup[]
  onRegion: (region: string) => void
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  const summary = useGroupSummary()
  return (
    <Panel title={t('map.listTitle')} headingRef={headingRef}>
      {groups.length ? (
        <ul className={list}>
          {groups.map((group) => (
            <DrillButton key={group.region} title={format.region(group.region)} detail={summary(group)}
              onClick={() => { onRegion(group.region) }} />
          ))}
        </ul>
      ) : <p className="m-0 rounded-md border border-dashed border-ink-muted/60 p-4 text-ink-muted">{t('map.empty')}</p>}
    </Panel>
  )
}

// Cases an officer may open one by one: only those sent to a person. Everything else stays a count.
// The map page loads the cases once (for its pins) and every panel filters that same list.
export type CasesResource = Resource<Listing<AuthorityCase>>

function EscalatedCases({ cases, inArea, emptyText, backToMap, title }: {
  cases: CasesResource
  inArea: (item: AuthorityCase) => boolean
  emptyText: string
  backToMap: string
  title?: string
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  const matches = cases.data ? sortQueue(cases.data.items.filter(inArea)) : undefined

  return (
    <div className="flex flex-col gap-3 border-t border-line pt-4">
      <h4 className="m-0 text-base font-bold text-navy">
        {title ?? t('map.casesTitle')}{matches ? ` (${matches.length})` : ''}
      </h4>
      <ResourceState resource={cases} />
      {matches && !matches.length ? <p className="m-0 text-ink-muted">{emptyText}</p> : null}
      {matches?.length ? (
        <>
          <ul className={list}>
            {matches.map((item) => (
              <li key={item.id} className="flex flex-col gap-2 rounded-md border border-line bg-surface p-4">
                <span className="flex flex-wrap gap-2">
                  <StatusBadge status={item.status} />
                  <PriorityBadge priority={item.priority} />
                  <SeverityBadge severity={item.severity} />
                  <OutsideAreaBadge inJurisdiction={item.inJurisdiction} />
                </span>
                <span className="font-semibold">
                  {item.incidentType ? t(`incidentTypes.${item.incidentType}`) : t('queue.noType')} · {format.when(item)}
                </span>
                {item.summary
                  ? <><span>{format.caseText(item).summary}</span><span className="text-sm text-ink-muted">{t('case.estimate')}</span></>
                  : <span className="text-ink-muted">{t(item.analysis === 'failed' ? 'case.analysisFailed' : 'case.noSummary')}</span>}
                <Link
                  to={`/console/cases/${encodeURIComponent(item.id)}`}
                  state={{ backToMap }}
                  className="inline-flex min-h-12 items-center gap-1 self-start font-semibold text-navy underline"
                >
                  {t('map.openCase', { id: caseLabel(item) })}
                  <ChevronRight className="size-4" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
          <p className="m-0 text-sm text-ink-muted">{t('map.casesNote')}</p>
        </>
      ) : null}
    </div>
  )
}

// The mobile app's reported-area swatch: coral fill with a deep-coral outline.
const areaSwatch = 'border-coral-deep bg-coral/40'

function AreaButtons({ areas, name, onOpen }: { areas: HotspotArea[]; name: (area: HotspotArea) => string; onOpen: (area: HotspotArea) => void }) {
  const { t } = useTranslation('console')
  return areas.map((area) => {
    const issues = areaIssues(area)
    return (
      <DrillButton
        key={area.id}
        swatch={areaSwatch}
        title={name(area)}
        detail={[t('map.reportCount', { count: area.reportCount }), issues[0] ? t(issues[0].labelKey) : undefined]
          .filter(Boolean).join(' · ')}
        onClick={() => { onOpen(area) }}
      />
    )
  })
}

export function RegionPanel({ headingRef, group, areaName, onArea, backToMap, cases }: {
  headingRef: Ref<HTMLHeadingElement>
  group: RegionGroup
  cases: CasesResource
  areaName: (area: HotspotArea) => string
  onArea: (area: HotspotArea) => void
  backToMap: string
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  const summary = useGroupSummary()
  return (
    <Panel title={format.region(group.region)} headingRef={headingRef}>
      {group.areas.some((area) => area.inJurisdiction === false) ? <p className="m-0 font-semibold text-ink-muted">{t('scope.outsideRegion')}</p> : null}
      <p className="m-0 text-ink-muted">{summary(group)}. {group.areas.length || group.pins.length ? t('map.pickArea') : ''}</p>
      {group.areas.length ? <ul className={list}><AreaButtons areas={group.areas} name={areaName} onOpen={onArea} /></ul> : null}
      <EscalatedCases
        key={group.region}
        cases={cases}
        inArea={(item) => item.region === group.region}
        emptyText={t('map.noRegionCases')}
        backToMap={backToMap}
      />
    </Panel>
  )
}

// Laid out like the mobile app's area card: the count in a coral circle, the issue chips, then the facts.
export function AreaPanel({ headingRef, area, title, windowDays, pins, cases, backToMap }: {
  headingRef: Ref<HTMLHeadingElement>
  area: HotspotArea
  title: string
  windowDays?: number
  pins: CasePin[]
  cases: CasesResource
  backToMap: string
}) {
  const { t } = useTranslation('console')
  const issues = areaIssues(area)
  const inside = new Set(casesInArea(area, pins).map((item) => item.id))

  return (
    <Panel title={title} headingRef={headingRef}>
      {area.inJurisdiction === false ? <p className="m-0 font-semibold text-ink-muted">{t('scope.outsideRegion')}</p> : null}
      <div className="flex items-center gap-4">
        <span aria-hidden className="grid h-14 min-w-14 place-items-center rounded-full border-2 border-coral-deep bg-coral-soft px-2 text-2xl font-extrabold text-navy">
          {area.reportCount}
        </span>
        <p className="m-0 text-lg">
          {windowDays
            ? t('map.reportCountDays', { count: area.reportCount, days: windowDays })
            : t('map.reportCount', { count: area.reportCount })}
        </p>
      </div>

      <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
        <h4 className="m-0 text-base font-bold text-navy">{t('map.reportedTitle')}</h4>
        {issues.length ? (
          <>
            <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
              {issues.map(({ key, icon: Icon, color, labelKey }) => (
                <li key={key} className="inline-flex items-center gap-1.5 rounded-full bg-navy-soft px-3 py-1 text-sm font-semibold text-navy">
                  <Icon className="size-4 shrink-0" style={{ color }} aria-hidden />
                  {t(labelKey)}
                </li>
              ))}
            </ul>
            <p className="m-0 text-sm text-ink-muted">{t('map.mostCommon')}</p>
          </>
        ) : <p className="m-0 text-ink-muted">{t('map.notRecorded')}</p>}
      </div>

      <ul className="m-0 flex list-none flex-col gap-2 rounded-md bg-mint-soft p-4">
        <li className="flex items-start gap-2">
          <Ruler className="mt-1 size-4 shrink-0 text-navy" aria-hidden />
          <span>{t('map.radius', { km: (area.radiusM / 1000).toFixed(1) })}</span>
        </li>
        <li className="flex items-start gap-2">
          <Info className="mt-1 size-4 shrink-0 text-navy" aria-hidden />
          <span>{t('map.approximate')}</span>
        </li>
      </ul>

      <EscalatedCases
        key={area.id}
        cases={cases}
        inArea={(item) => inside.has(item.id)}
        emptyText={t('map.noAreaCases')}
        backToMap={backToMap}
        title={t('map.areaCasesTitle')}
      />

      <p className="m-0 text-sm text-ink-muted">{t('map.sameAsTravellers')}</p>
    </Panel>
  )
}

// One case pin: the cases sent to a person whose report fell in this ~1 km grid cell.
export function CasePinPanel({ headingRef, pin, cases, backToMap }: {
  headingRef: Ref<HTMLHeadingElement>
  pin: CasePin
  cases: CasesResource
  backToMap: string
}) {
  const { t } = useTranslation('console')
  const ids = new Set(pin.cases.map((item) => item.id))
  return (
    <Panel title={t('map.cellTitle', { cell: pin.id })} headingRef={headingRef}>
      <p className="m-0 flex items-start gap-2 text-sm text-ink-muted">
        <MapPin className="mt-0.5 size-4 shrink-0 text-navy" aria-hidden />
        <span>{t('map.cellNote')}</span>
      </p>
      <EscalatedCases
        key={pin.id}
        cases={cases}
        inArea={(item) => ids.has(item.id)}
        emptyText={t('map.noCellCases')}
        backToMap={backToMap}
        title={t('map.cellCasesTitle')}
      />
    </Panel>
  )
}

export function DistrictPanel({ headingRef, districtId, total, backToMap, cases }: {
  headingRef: Ref<HTMLHeadingElement>
  districtId: string
  total: DistrictTotal
  backToMap: string
  cases: CasesResource
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  return (
    <Panel title={format.district(districtId)} headingRef={headingRef}>
      {isPublished(total) ? <p className="m-0">{t('map.districtOnly', { count: total.reportCount ?? 0 })}</p> : null}
      <EscalatedCases
        key={districtId}
        cases={cases}
        inArea={(item) => item.area?.kind === 'district' && item.area.districtId === districtId}
        emptyText={t('map.noDistrictCases')}
        backToMap={backToMap}
      />
    </Panel>
  )
}
