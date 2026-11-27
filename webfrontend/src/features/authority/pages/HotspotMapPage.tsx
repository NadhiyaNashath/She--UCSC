import { ChevronRight, MapPinOff } from 'lucide-react'
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'

import { baseMap } from '../../../config/maps'
import { type HotspotCell, MIN_HOTSPOT_REPORTS } from '../../../services/authority/types'
import { activityBands } from '../activity'
import { AreasPanel, CellPanel, DistrictPanel } from '../components/HotspotDrilldown'
import type { MapFocus } from '../components/HotspotMapCanvas'
import { Note, ResourceState, StubNotice } from '../components/Notices'
import { useConsole } from '../consoleContext'
import { useFormat } from '../format'
import { useCellNames, useMapMarkers } from '../hooks/useMapMarkers'
import { useResource } from '../hooks/useResource'
import { centresOf, groupByDistrict, isPublished } from '../hotspotAreas'

// Leaflet is only downloaded when the map is opened.
const HotspotMapCanvas = lazy(() => import('../components/HotspotMapCanvas'))

function Legend() {
  const { t } = useTranslation('console')
  return (
    <section aria-label={t('map.legendTitle')} className="rounded-lg border border-line bg-surface p-4">
      <h3 className="mb-3 text-base font-bold">{t('map.legendTitle')}</h3>
      <ul className="m-0 flex list-none flex-wrap gap-x-6 gap-y-2 p-0">
        <li className="flex items-center gap-2">
          <span className="size-5 rounded-full border-4 border-double border-navy bg-surface" aria-hidden />
          {t('map.districtMarker')}
        </li>
        {activityBands.map((band) => (
          <li key={band.key} className="flex items-center gap-2">
            <span className={`size-5 rounded-sm border-2 border-navy ${band.swatch}`} aria-hidden />
            {t(`map.bands.${band.key}`)}
          </li>
        ))}
        <li className="flex items-center gap-2">
          <span className="size-5 rounded-sm border-2 border-dashed border-ink-muted bg-activity-insufficient" aria-hidden />
          {t('map.bands.insufficient')}
        </li>
      </ul>
      <p className="m-0 mt-3 text-sm text-ink-muted">{t('map.honesty', { minimum: MIN_HOTSPOT_REPORTS })}</p>
    </section>
  )
}

export function HotspotMapPage() {
  const { t } = useTranslation('console')
  const { source, country } = useConsole()
  const format = useFormat()
  const hotspots = useResource('hotspots', () => source.getHotspots())
  // The open level lives in the address, so the browser's Back button goes up a level or returns from a case.
  const [params, setParams] = useSearchParams()

  const cells = useMemo(
    () => [...(hotspots.data?.cells ?? [])].sort((a, b) => b.reportCount - a.reportCount),
    [hotspots.data],
  )
  const { groups, ungrouped } = useMemo(() => groupByDistrict(cells), [cells])
  const totals = hotspots.data?.districtTotals
  const mapped = cells.filter((cell) => cell.centre).length

  // Only published cells and districts can be opened; anything else in the address is ignored.
  const cell = cells.find((item) => item.cellId === params.get('cell'))
  const wanted = cell ? cell.districtId : params.get('district') ?? undefined
  const group = groups.find((item) => item.districtId === wanted)
  const total = totals?.find((item) => item.districtId === wanted)
  const districtId = wanted && (group || (total && isPublished(total))) ? wanted : undefined
  const level = cell ? `cell:${cell.cellId}` : districtId ? `district:${districtId}` : 'country'

  const open = useCallback((next: { district?: string; cell?: string }) => {
    const query = new URLSearchParams()
    if (next.district) query.set('district', next.district)
    if (next.cell) query.set('cell', next.cell)
    setParams(query)
  }, [setParams])
  const openCell = useCallback((item: HotspotCell) => { open({ district: item.districtId, cell: item.cellId }) }, [open])

  // Move to the new panel when the level changes. For a cell this also scrolls to it on small screens.
  const heading = useRef<HTMLHeadingElement>(null)
  const previousLevel = useRef(level)
  useEffect(() => {
    if (previousLevel.current === level) return
    previousLevel.current = level
    heading.current?.focus({ preventScroll: true })
    // What was reported in a cell starts at the top of the screen, which on a phone is below the map.
    if (level.startsWith('cell:')) heading.current?.scrollIntoView?.({ block: 'start' })
  }, [level])

  const { cellName, fullCellName } = useCellNames()

  const focus: MapFocus = cell?.centre
    ? { points: [cell.centre], maxZoom: baseMap.cellFocusZoom }
    : { points: districtId && group ? centresOf(group.cells) : [], maxZoom: baseMap.districtZoom }

  const trail = [
    { key: 'country', label: format.countryName() ?? t('map.wholeCountry'), go: () => { open({}) } },
    ...(districtId ? [{ key: 'district', label: format.district(districtId), go: () => { open({ district: districtId }) } }] : []),
    // Always the last step, so it is shown as text and never needs to be opened.
    ...(cell ? [{ key: 'cell', label: cellName(cell), go: undefined }] : []),
  ]
  const backToMap = `/console/map${params.size ? `?${params.toString()}` : ''}`

  const markers = useMapMarkers(cells, groups, ungrouped, group?.districtId, cell?.cellId)

  return (
    <div className="flex flex-col gap-4">
      <h2 className="text-2xl">{t('map.title')}</h2>
      <StubNotice show={source.mode === 'api' && hotspots.data?.stub === true} />
      {source.mode === 'api' ? <Note>{t('map.jurisdiction')}</Note> : null}
      <Legend />
      <ResourceState resource={hotspots} />

      {hotspots.data ? (
        <>
          {cells.length && mapped < cells.length ? (
            <p className="m-0 flex items-start gap-2 text-ink-muted">
              <MapPinOff className="mt-1 size-5 shrink-0" aria-hidden />
              <span>{t('map.unmapped', { count: cells.length - mapped })}</span>
            </p>
          ) : null}

          <nav aria-label={t('map.trailLabel')}>
            <ol className="m-0 flex list-none flex-wrap items-center gap-x-2 p-0">
              {trail.map((step, index) => (
                <li key={step.key} className="flex min-w-0 items-center gap-2">
                  {index ? <ChevronRight className="size-4 shrink-0 text-ink-muted" aria-hidden /> : null}
                  {index === trail.length - 1
                    ? <span aria-current="location" className="inline-flex min-h-12 items-center font-bold break-all">{step.label}</span>
                    : <button type="button" onClick={step.go} className="min-h-12 font-semibold text-navy underline">{step.label}</button>}
                </li>
              ))}
            </ol>
          </nav>

          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <div className="flex min-w-0 flex-col gap-3 lg:sticky lg:top-24">
              <ResourceState resource={country} />
              {country.data ? (
                <Suspense fallback={<p role="status" className="m-0 py-8 text-ink-muted">{t('map.loadingMap')}</p>}>
                  <HotspotMapCanvas
                    region={country.data.map_region}
                    markers={markers}
                    focus={focus}
                    onSelect={(marker) => {
                      if (marker.kind === 'district') { open({ district: marker.id }); return }
                      const match = cells.find((item) => item.cellId === marker.id)
                      if (match) openCell(match)
                    }}
                    label={t('map.canvasLabel', { country: format.countryName() })}
                    zoomInLabel={t('map.zoomIn')}
                    zoomOutLabel={t('map.zoomOut')}
                  />
                </Suspense>
              ) : null}
            </div>

            {/* The panel carries everything the map shows, for keyboard and screen-reader users. */}
            {cell ? (
              <CellPanel key={cell.cellId} headingRef={heading} cell={cell} title={fullCellName(cell)} backToMap={backToMap} />
            ) : districtId ? (
              <DistrictPanel key={districtId} headingRef={heading} districtId={districtId} group={group} total={total}
                cellName={cellName} onCell={openCell} backToMap={backToMap} />
            ) : (
              <AreasPanel headingRef={heading} groups={groups} ungrouped={ungrouped} cellName={cellName}
                onDistrict={(id) => { open({ district: id }) }} onCell={openCell} />
            )}
          </div>

          {level === 'country' ? (
            <section aria-label={t('map.districtTitle')} className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
              <h3 className="text-lg font-bold">{t('map.districtTitle')}</h3>
              <p className="m-0 text-sm text-ink-muted">{t('map.districtNote')}</p>
              {totals === null || totals === undefined ? <p className="m-0 text-ink-muted">{t('notProvided')}</p> : null}
              {totals?.length ? (
                <ul className="m-0 grid list-none gap-3 p-0 sm:grid-cols-3">
                  {totals.map((item) => {
                    const body = (
                      <>
                        <span className="block text-sm text-ink-muted">{format.district(item.districtId)}</span>
                        <span className="block font-semibold">
                          {isPublished(item) ? t('map.reportCount', { count: item.reportCount ?? 0 }) : t('map.bands.insufficient')}
                        </span>
                      </>
                    )
                    return (
                      <li key={item.districtId}>
                        {isPublished(item) ? (
                          <button type="button" onClick={() => { open({ district: item.districtId }) }}
                            className="flex w-full items-center justify-between gap-3 rounded-md border border-line p-3 text-left hover:border-navy hover:bg-mint-soft">
                            <span>{body}</span>
                            <ChevronRight className="size-5 shrink-0 text-navy" aria-hidden />
                          </button>
                        ) : <div className="rounded-md border border-dashed border-line p-3">{body}</div>}
                      </li>
                    )
                  })}
                </ul>
              ) : null}
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  )
}
