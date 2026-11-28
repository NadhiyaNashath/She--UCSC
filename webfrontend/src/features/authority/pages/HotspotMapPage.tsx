import { ChevronRight } from 'lucide-react'
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'

import { baseMap } from '../../../config/maps'
import { type HotspotArea, MIN_HOTSPOT_REPORTS } from '../../../services/authority/types'
import { AreaPanel, AreasPanel, CasePinPanel, DistrictPanel, RegionPanel } from '../components/HotspotDrilldown'
import type { MapFocus } from '../components/HotspotMapCanvas'
import { ResourceState } from '../components/Notices'
import { ScopeSwitch } from '../components/ScopeSwitch'
import { useConsole } from '../consoleContext'
import { useFormat } from '../format'
import { useAreaNames, useMapMarkers } from '../hooks/useMapMarkers'
import { useResource } from '../hooks/useResource'
import { centresOf, groupByRegion, isPublished } from '../hotspotAreas'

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
          {t('map.regionMarker')}
        </li>
        <li className="flex items-center gap-2">
          <span className="size-5 rounded-full border-2 border-coral-deep bg-coral/40" aria-hidden />
          {t('map.legendArea')}
        </li>
        <li className="flex items-center gap-2">
          <span className="size-4 rotate-[-45deg] rounded-[50%_50%_50%_0] border-2 border-surface bg-navy shadow-card" aria-hidden />
          {t('map.legendCase')}
        </li>
        <li className="flex items-center gap-2">
          <span className="size-5 rounded-sm border-2 border-dashed border-ink-muted bg-surface" aria-hidden />
          {t('map.bands.insufficient')}
        </li>
      </ul>
      <p className="m-0 mt-3 text-sm text-ink-muted">{t('map.shading')} {t('map.honesty', { minimum: MIN_HOTSPOT_REPORTS })}</p>
    </section>
  )
}

export function HotspotMapPage() {
  const { t } = useTranslation('console')
  const { source, country, scope } = useConsole()
  const format = useFormat()
  const hotspots = useResource(`hotspots:${scope}`, () => source.getHotspots(scope))
  // Cases sent to a person, for the pins and every panel's case list. Loaded once per view.
  const cases = useResource(`map-cases:${scope}`, () => source.listCases(scope))
  // The open level lives in the address, so the browser's Back button goes up a level or returns from a case.
  const [params, setParams] = useSearchParams()

  const areas = useMemo(
    () => [...(hotspots.data?.areas ?? [])].sort((a, b) => b.reportCount - a.reportCount),
    [hotspots.data],
  )
  const groups = useMemo(() => groupByRegion(areas, cases.data?.items ?? []), [areas, cases.data])
  const totals = hotspots.data?.districtTotals

  // Only published areas, regions and districts can be opened; anything else in the address is ignored.
  const area = areas.find((item) => item.id === params.get('area'))
  const group = groups.find((item) => item.region === (area ? area.region : params.get('region')))
  const pin = area ? undefined : group?.pins.find((item) => item.id === params.get('cell'))
  const total = totals?.find((item) => item.districtId === params.get('district'))
  const districtId = !group && total && isPublished(total) ? total.districtId : undefined
  const level = area ? `area:${area.id}` : pin ? `cell:${pin.id}` : group ? `region:${group.region}`
    : districtId ? `district:${districtId}` : 'country'

  const open = useCallback((next: { region?: string; area?: string; cell?: string; district?: string }) => {
    const query = new URLSearchParams()
    if (next.region) query.set('region', next.region)
    if (next.area) query.set('area', next.area)
    if (next.cell) query.set('cell', next.cell)
    if (next.district) query.set('district', next.district)
    setParams(query)
  }, [setParams])
  const openArea = useCallback((item: HotspotArea) => { open({ region: item.region, area: item.id }) }, [open])

  // Move to the new panel when the level changes. For an area this also scrolls to it on small screens.
  const heading = useRef<HTMLHeadingElement>(null)
  const previousLevel = useRef(level)
  useEffect(() => {
    if (previousLevel.current === level) return
    previousLevel.current = level
    heading.current?.focus({ preventScroll: true })
    // What was reported in an area starts at the top of the screen, which on a phone is below the map.
    if (level.startsWith('area:') || level.startsWith('cell:')) heading.current?.scrollIntoView?.({ block: 'start' })
  }, [level])

  const { areaName, fullAreaName } = useAreaNames()

  const focus: MapFocus = area || pin
    ? { points: [(area ?? pin)!.centre], maxZoom: baseMap.cellFocusZoom }
    : { points: group ? centresOf(group) : [], maxZoom: baseMap.districtZoom }

  const trail = [
    { key: 'country', label: format.countryName() ?? t('map.wholeCountry'), go: () => { open({}) } },
    ...(group ? [{ key: 'region', label: format.region(group.region), go: () => { open({ region: group.region }) } }] : []),
    ...(districtId ? [{ key: 'district', label: format.district(districtId), go: undefined }] : []),
    // Always the last step, so it is shown as text and never needs to be opened.
    ...(area ? [{ key: 'area', label: areaName(area), go: undefined }] : []),
    ...(pin ? [{ key: 'cell', label: t('map.cellTitle', { cell: pin.id }), go: undefined }] : []),
  ]
  const backToMap = `/console/map${params.size ? `?${params.toString()}` : ''}`

  const markers = useMapMarkers(groups, group?.region, area?.id, pin?.id)

  return (
    <div className="flex flex-col gap-4">
      <h2 className="text-2xl">{t('map.title')}</h2>
      <ScopeSwitch />
      <Legend />
      <ResourceState resource={hotspots} />

      {hotspots.data ? (
        <>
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
                      if (marker.kind === 'region') { open({ region: marker.id }); return }
                      if (marker.kind === 'case') { if (group) open({ region: group.region, cell: marker.id }); return }
                      const match = areas.find((item) => item.id === marker.id)
                      if (match) openArea(match)
                    }}
                    label={t('map.canvasLabel', { country: format.countryName() })}
                    zoomInLabel={t('map.zoomIn')}
                    zoomOutLabel={t('map.zoomOut')}
                  />
                </Suspense>
              ) : null}
            </div>

            {/* The panel carries everything the map shows, for keyboard and screen-reader users. */}
            {area ? (
              <AreaPanel key={area.id} headingRef={heading} area={area} title={fullAreaName(area)}
                windowDays={hotspots.data.windowDays} pins={group?.pins ?? []} cases={cases} backToMap={backToMap} />
            ) : pin ? (
              <CasePinPanel key={pin.id} headingRef={heading} pin={pin} cases={cases} backToMap={backToMap} />
            ) : group ? (
              <RegionPanel key={group.region} headingRef={heading} group={group} areaName={areaName}
                onArea={openArea} backToMap={backToMap} cases={cases} />
            ) : districtId && total ? (
              <DistrictPanel key={districtId} headingRef={heading} districtId={districtId} total={total} backToMap={backToMap}
                cases={cases} />
            ) : (
              <AreasPanel headingRef={heading} groups={groups} onRegion={(id) => { open({ region: id }) }} />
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
