import { ChevronRight } from 'lucide-react'
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'

import { baseMap } from '../../../config/maps'
import type { ViewScope } from '../../../services/authority/types'
import type { MapArea, MapFocus, MapPin, MapRegion, MapSelection } from '../components/HotspotMapCanvas'
import { AreaPanel, CasePanel, PinPanel, ProvinceList, ProvincePanel } from '../components/MapPanels'
import { ResourceState } from '../components/Notices'
import { ScopeSwitch } from '../components/ScopeSwitch'
import { caseLabel } from '../caseId'
import { useConsole } from '../consoleContext'
import { useFormat } from '../format'
import { useResource } from '../hooks/useResource'
import { casesInArea, provinceGroups } from '../hotspotAreas'

// Leaflet is only downloaded when the map is opened.
const HotspotMapCanvas = lazy(() => import('../components/HotspotMapCanvas'))

function Legend({ days }: { days?: number }) {
  const { t } = useTranslation('console')
  return (
    <ul className="m-0 flex list-none flex-wrap gap-x-6 gap-y-2 p-0 text-sm text-ink-muted">
      <li className="flex items-center gap-2">
        <span className="grid size-6 place-items-center rounded-full border-2 border-surface bg-navy text-xs font-bold text-white shadow-card" aria-hidden>3</span>
        {t('map.legendProvince')}
      </li>
      <li className="flex items-center gap-2">
        <span className="size-4 rotate-[-45deg] rounded-[50%_50%_50%_0] border-2 border-surface bg-navy shadow-card" aria-hidden />
        {t('map.legendCases')}
      </li>
      <li className="flex items-center gap-2">
        <span className="size-5 rounded-full border border-coral-deep bg-coral/40" aria-hidden />
        {t('map.legendAreas', { days: days ?? 30 })}
      </li>
    </ul>
  )
}

export function HotspotMapPage() {
  const { t } = useTranslation('console')
  const { source, country } = useConsole()
  const format = useFormat()
  const regionName = format.region
  // Starts with every province of the country; "My area" narrows it. Outside the officer's own area cases can be read,
  // not decided.
  const [scope, setScope] = useState<ViewScope>('all')
  const hotspots = useResource(`hotspots:${scope}`, () => source.getHotspots(scope))
  const cases = useResource(`map-cases:${scope}`, () => source.listCases(scope))
  // The open level lives in the address, so the browser's Back button goes back up a level.
  const [params, setParams] = useSearchParams()

  const districts = country.data?.districts
  const groups = useMemo(() => provinceGroups(cases.data?.items ?? [],
    (id) => districts?.[id]?.centre), [cases.data, districts])
  const allAreas = useMemo(() => hotspots.data?.areas ?? [], [hotspots.data])

  // Only what exists can be opened; anything else in the address is ignored. A pin alone names its province.
  const regionParam = params.get('region')
  const pinParam = params.get('pin')
  const openRegion = useMemo(() => (groups.find((item) => item.region === regionParam)
    ?? groups.find((item) => item.pins.some((pin) => pin.id === pinParam)))?.region, [groups, regionParam, pinParam])
  const group = groups.find((item) => item.region === openRegion)
  const pin = group?.pins.find((item) => item.id === pinParam)
  const area = group && !pin ? allAreas.find((item) => item.id === params.get('area') && item.region === group.region) : undefined
  const openCase = group?.cases.find((item) => item.id === params.get('case'))
  const areas = useMemo(() => allAreas.filter((item) => item.region === openRegion), [allAreas, openRegion])

  const go = useCallback((next: { region?: string; pin?: string; area?: string; case?: string }) => {
    setParams(Object.fromEntries(Object.entries(next).filter(([, value]) => value)) as Record<string, string>)
  }, [setParams])
  const level = { region: group?.region, pin: pin?.id, area: area?.id }

  const mapRegions = useMemo(() => groups.filter((item) => item.centre && item.region !== openRegion)
    .map((item): MapRegion => ({
      id: item.region, centre: item.centre!, count: item.cases.length,
      label: t('map.provinceMarkerLabel', { count: item.cases.length, region: regionName(item.region) }),
    })), [groups, openRegion, regionName, t])
  const mapPins = useMemo(() => (groups.find((item) => item.region === openRegion)?.pins ?? []).map((item): MapPin => ({
    id: item.id, centre: item.centre, count: item.cases.length,
    label: t('map.caseMarkerLabel', { count: item.cases.length, region: regionName(item.region) }),
  })), [groups, openRegion, regionName, t])
  const mapAreas = useMemo(() => areas.map((item): MapArea => ({
    id: item.id, centre: item.centre, radiusM: item.radiusM, intensity: item.intensity,
    label: t('map.areaMarkerLabel', { count: item.reportCount, region: regionName(item.region) }),
  })), [areas, regionName, t])
  const selectionKey = pin ? `pin:${pin.id}` : area ? `area:${area.id}` : ''
  const selected = useMemo((): MapSelection | undefined => {
    const at = selectionKey.indexOf(':')
    return at > 0 ? { kind: selectionKey.slice(0, at) as MapSelection['kind'], id: selectionKey.slice(at + 1) } : undefined
  }, [selectionKey])

  // The map moves only between the country and a province.
  const focus: MapFocus = group
    ? {
      key: `region:${group.region}`,
      points: group.pins.length || areas.length
        ? [...group.pins.map((item) => item.centre), ...areas.map((item) => item.centre)]
        : group.centre ? [group.centre] : [],
      maxZoom: baseMap.districtZoom + 1,
    }
    : { key: `country:${scope}`, points: groups.flatMap((item) => (item.centre ? [item.centre] : [])), maxZoom: baseMap.districtZoom }

  // Move to the panel when the level changes, so keyboard and screen-reader users land on what they opened.
  const heading = useRef<HTMLHeadingElement>(null)
  const levelKey = `${group?.region ?? ''}|${pin?.id ?? ''}|${area?.id ?? ''}|${openCase?.id ?? ''}`
  const previous = useRef(levelKey)
  useEffect(() => {
    if (previous.current === levelKey) return
    previous.current = levelKey
    heading.current?.focus({ preventScroll: true })
  }, [levelKey])

  const trail = [
    { key: 'country', label: format.countryName() ?? '', go: () => { go({}) } },
    ...(group ? [{ key: 'region', label: format.region(group.region), go: () => { go({ region: group.region }) } }] : []),
    ...(pin ? [{ key: 'pin', label: t('map.caseCount', { count: pin.cases.length }), go: () => { go(level) } }] : []),
    ...(area ? [{ key: 'area', label: t('map.legendArea'), go: () => { go(level) } }] : []),
    ...(openCase ? [{ key: 'case', label: t('case.name', { id: caseLabel(openCase) }), go: undefined }] : []),
  ]
  const openCaseHere = (id: string) => { go({ ...level, case: id }) }

  return (
    <div className="flex flex-col gap-4">
      <h2 className="text-2xl">{t('map.title')}</h2>
      <ScopeSwitch value={scope} onChange={(next) => { setScope(next); go({}) }} />
      <ResourceState resource={cases} />
      <ResourceState resource={country} />

      {cases.data ? (
        <nav aria-label={t('map.trailLabel')}>
          <ol className="m-0 flex list-none flex-wrap items-center gap-x-2 p-0">
            {trail.map((step, index) => (
              <li key={step.key} className="flex min-w-0 items-center gap-2">
                {index ? <ChevronRight className="size-4 shrink-0 text-ink-muted" aria-hidden /> : null}
                {index === trail.length - 1
                  ? <span aria-current="location" className="inline-flex min-h-12 items-center font-bold">{step.label}</span>
                  : <button type="button" onClick={step.go} className="min-h-12 font-semibold text-navy underline">{step.label}</button>}
              </li>
            ))}
          </ol>
        </nav>
      ) : null}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex min-w-0 flex-col gap-3 lg:sticky lg:top-24">
          {country.data && cases.data ? (
            <Suspense fallback={<p role="status" className="m-0 py-8 text-ink-muted">{t('map.loadingMap')}</p>}>
              <HotspotMapCanvas
                region={country.data.map_region}
                regions={mapRegions}
                areas={mapAreas}
                pins={mapPins}
                selected={selected}
                focus={focus}
                onSelect={(next) => {
                  if (next.kind === 'region') go({ region: next.id })
                  else if (group) go({ region: group.region, [next.kind]: next.id })
                }}
                label={t('map.canvasLabel', { country: format.countryName() })}
                zoomInLabel={t('map.zoomIn')}
                zoomOutLabel={t('map.zoomOut')}
              />
            </Suspense>
          ) : null}
          <Legend days={hotspots.data?.windowDays} />
        </div>

        {cases.data ? (
          openCase ? (
            <CasePanel caseId={openCase.id} onBack={() => { go(level) }} onRecorded={cases.reload} />
          ) : pin && group ? (
            <PinPanel region={group.region} cases={pin.cases} headingRef={heading} onCase={openCaseHere} />
          ) : area ? (
            <AreaPanel area={area} windowDays={hotspots.data?.windowDays} cases={casesInArea(area, group?.pins ?? [])}
              headingRef={heading} onCase={openCaseHere} />
          ) : group ? (
            <ProvincePanel group={group} headingRef={heading} onCase={openCaseHere} />
          ) : (
            <ProvinceList groups={groups} headingRef={heading} onOpen={(region) => { go({ region }) }} />
          )
        ) : null}
      </div>
    </div>
  )
}
