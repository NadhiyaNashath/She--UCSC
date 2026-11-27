// The three levels of the hotspot map: areas, one district's cells, and what was reported in one cell.
import { ChevronRight, Sparkles } from 'lucide-react'
import type { PropsWithChildren, ReactNode, Ref } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { type AuthorityCase, type DistrictTotal, type HotspotCell, MIN_HOTSPOT_REPORTS, type Tally } from '../../../services/authority/types'
import { bandFor } from '../activity'
import { useConsole } from '../consoleContext'
import { useFormat } from '../format'
import { useGroupSummary } from '../hooks/useGroupSummary'
import { useResource } from '../hooks/useResource'
import { type DistrictGroup, isPublished } from '../hotspotAreas'
import { sortQueue } from '../queue'
import { SeverityBadge, StatusBadge } from './Badges'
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
        {swatch ? <span className={`size-6 shrink-0 rounded-sm border-2 border-navy ${swatch}`} aria-hidden /> : null}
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

function CellButtons({ cells, name, onOpen }: { cells: HotspotCell[]; name: (cell: HotspotCell) => string; onOpen: (cell: HotspotCell) => void }) {
  const { t } = useTranslation('console')
  return cells.map((cell) => {
    const band = bandFor(cell.reportCount)
    return (
      <DrillButton
        key={cell.cellId}
        swatch={band.swatch}
        title={name(cell)}
        detail={<>{t('map.reportCount', { count: cell.reportCount })} · {t(`map.bands.${band.key}`)}{cell.centre ? '' : ` · ${t('map.noPosition')}`}</>}
        onClick={() => { onOpen(cell) }}
      />
    )
  })
}

export function AreasPanel({ headingRef, groups, ungrouped, cellName, onDistrict, onCell }: {
  headingRef: Ref<HTMLHeadingElement>
  groups: DistrictGroup[]
  ungrouped: HotspotCell[]
  cellName: (cell: HotspotCell) => string
  onDistrict: (districtId: string) => void
  onCell: (cell: HotspotCell) => void
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  const summary = useGroupSummary()
  return (
    <Panel title={t('map.listTitle')} headingRef={headingRef}>
      {groups.length || ungrouped.length ? (
        <ul className={list}>
          {groups.map((group) => (
            <DrillButton key={group.districtId} title={format.district(group.districtId)} detail={summary(group)}
              onClick={() => { onDistrict(group.districtId) }} />
          ))}
          <CellButtons cells={ungrouped} name={cellName} onOpen={onCell} />
        </ul>
      ) : <p className="m-0 rounded-md border border-dashed border-ink-muted/60 p-4 text-ink-muted">{t('map.empty')}</p>}
    </Panel>
  )
}

// Cases an officer may open one by one: only those sent to a person. Everything else stays a count.
function EscalatedCases({ inArea, emptyText, backToMap }: {
  inArea: (item: AuthorityCase) => boolean
  emptyText: string
  backToMap: string
}) {
  const { t } = useTranslation('console')
  const { source } = useConsole()
  const format = useFormat()
  const cases = useResource('hotspot-cases', () => source.listCases())
  const matches = cases.data ? sortQueue(cases.data.items.filter(inArea)) : undefined
  // If some case has no area, an empty result does not show that there is none here.
  const unknown = Boolean(matches && !matches.length && cases.data?.items.some((item) => !item.area))

  return (
    <div className="flex flex-col gap-3 border-t border-line pt-4">
      <h4 className="m-0 text-base font-bold text-navy">
        {t('map.casesTitle')}{matches && !unknown ? ` (${matches.length})` : ''}
      </h4>
      <ResourceState resource={cases} />
      {unknown ? <p className="m-0 text-ink-muted">{t('map.casesUnknown')}</p> : null}
      {matches && !matches.length && !unknown ? <p className="m-0 text-ink-muted">{emptyText}</p> : null}
      {matches?.length ? (
        <>
          <ul className={list}>
            {matches.map((item) => (
              <li key={item.id} className="flex flex-col gap-2 rounded-md border border-line bg-surface p-4">
                <span className="flex flex-wrap gap-2">
                  <StatusBadge status={item.status} />
                  <SeverityBadge severity={item.severity} />
                </span>
                <span className="font-semibold">
                  {item.incidentType ? t(`incidentTypes.${item.incidentType}`) : t('notProvided')} · {format.when(item)}
                </span>
                <span>{format.caseText(item).summary}</span>
                <span className="text-sm text-ink-muted">{t('case.estimate')}</span>
                <Link
                  to={`/console/cases/${encodeURIComponent(item.id)}`}
                  state={{ backToMap }}
                  className="inline-flex min-h-12 items-center gap-1 self-start font-semibold text-navy underline"
                >
                  {t('map.openCase', { id: item.id })}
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

export function DistrictPanel({ headingRef, districtId, group, total, cellName, onCell, backToMap }: {
  headingRef: Ref<HTMLHeadingElement>
  districtId: string
  group?: DistrictGroup
  total?: DistrictTotal
  cellName: (cell: HotspotCell) => string
  onCell: (cell: HotspotCell) => void
  backToMap: string
}) {
  const { t } = useTranslation('console')
  const format = useFormat()
  const summary = useGroupSummary()
  return (
    <Panel title={format.district(districtId)} headingRef={headingRef}>
      {group ? (
        <>
          <p className="m-0 text-ink-muted">{summary(group)}. {t('map.pickCell')}</p>
          <ul className={list}><CellButtons cells={group.cells} name={cellName} onOpen={onCell} /></ul>
        </>
      ) : null}
      {total && isPublished(total) ? (
        <>
          <p className="m-0">{t('map.districtOnly', { count: total.reportCount ?? 0 })}</p>
          <EscalatedCases
            key={districtId}
            inArea={(item) => item.area?.kind === 'district' && item.area.districtId === districtId}
            emptyText={t('map.noDistrictCases')}
            backToMap={backToMap}
          />
        </>
      ) : null}
    </Panel>
  )
}

function TallyList<Key extends string>({ title, items, label }: { title: string; items: Tally<Key>[]; label: (key: Key) => string }) {
  return (
    <div className="flex flex-col gap-1">
      <h5 className="m-0 text-sm font-bold text-ink-muted">{title}</h5>
      <dl className="m-0 flex flex-col">
        {[...items].sort((a, b) => b.count - a.count).map((item) => (
          <div key={item.key} className="flex justify-between gap-4 border-b border-line py-2 last:border-b-0">
            <dt>{label(item.key)}</dt>
            <dd className="m-0 font-bold tabular-nums">{item.count}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

export function CellPanel({ headingRef, cell, title, backToMap }: {
  headingRef: Ref<HTMLHeadingElement>
  cell: HotspotCell
  title: string
  backToMap: string
}) {
  const { t } = useTranslation('console')
  const { source } = useConsole()
  const detail = useResource(`cell:${cell.cellId}`, () => source.getCellDetail(cell.cellId))
  const band = bandFor(cell.reportCount)
  const breakdown = detail.data && detail.data.reportCount >= MIN_HOTSPOT_REPORTS ? detail.data : null

  return (
    <Panel title={title} headingRef={headingRef}>
      <p className="m-0 flex items-center gap-3 font-semibold">
        <span className={`size-6 shrink-0 rounded-sm border-2 border-navy ${band.swatch}`} aria-hidden />
        {t('map.reportCount', { count: cell.reportCount })}
        {cell.centre ? '' : ` · ${t('map.noPosition')}`}
      </p>

      <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
        <h4 className="m-0 text-base font-bold text-navy">{t('map.reportedTitle')}</h4>
        <ResourceState resource={detail} />
        {breakdown ? (
          <>
            <p className="m-0 inline-flex items-center gap-2 self-start rounded-full bg-mint-light px-3 py-0.5 text-sm font-semibold text-navy">
              <Sparkles className="size-4" aria-hidden />
              {t('map.countsEstimate')}
            </p>
            <TallyList title={t('map.byType')} items={breakdown.incidentTypes} label={(key) => t(`incidentTypes.${key}`)} />
            <TallyList title={t('map.byPeriod')} items={breakdown.periods} label={(key) => t(`periods.${key}`)} />
          </>
        ) : null}
        {detail.data === null ? <p className="m-0 text-ink-muted">{t('map.noBreakdown')}</p> : null}
      </div>

      <EscalatedCases
        key={cell.cellId}
        inArea={(item) => item.area?.kind === 'coarse_point' && item.area.gridId === cell.cellId}
        emptyText={t('map.noCellCases')}
        backToMap={backToMap}
      />
    </Panel>
  )
}
