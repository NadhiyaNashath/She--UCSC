import 'leaflet/dist/leaflet.css'

import L from 'leaflet'
import { useEffect, useRef } from 'react'

import { baseMap } from '../../../config/maps'
import type { CountryConfig } from '../../../services/api/countries'
import type { Point } from '../hotspotAreas'
import { areaFillOpacity } from '../issueTypes'

// The whole country, from its configured bounds, so it fits a phone as well as a wide screen.
function countryBounds({ bounding_box: box }: CountryConfig['map_region']): L.LatLngBoundsExpression {
  return [[box.south, box.west], [box.north, box.east]]
}

const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

// Pin and area-count sizes in pixels, shared by the icons and the overlap check below.
const PIN: [number, number] = [34, 42]
const AREA_COUNT = 32

// Where to try an area's count when a pin covers it: straight below the pin first, then to either side.
const NUDGES: [number, number][] = [[0, 0]]
for (const step of [24, 36, 48, 60, 72]) NUDGES.push([0, step], [step, 0], [-step, 0], [step, step], [-step, step])

// True when a round count of this radius, centred at (x, y), touches the pin whose tip is at (tipX, tipY).
function touchesPin(x: number, y: number, radius: number, tipX: number, tipY: number) {
  const nearestX = Math.max(tipX - PIN[0] / 2, Math.min(x, tipX + PIN[0] / 2))
  const nearestY = Math.max(tipY - PIN[1], Math.min(y, tipY))
  return (x - nearestX) ** 2 + (y - nearestY) ** 2 < radius ** 2
}

// A case pin's tip must stay on its cell centre, so when it hides an area's report count (the two are often at almost
// the same place), the count moves aside instead. Measured on screen, so it is redone at every zoom.
function declutter(instance: L.Map, areaCounts: { marker: L.Marker; centre: Point }[], pins: Point[]) {
  const tips = pins.map(({ lat, lng }) => instance.latLngToContainerPoint([lat, lng]))
  const radius = AREA_COUNT / 2 + 4
  for (const { marker, centre } of areaCounts) {
    const element = marker.getElement()
    if (!element) continue
    const at = instance.latLngToContainerPoint([centre.lat, centre.lng])
    const [dx, dy] = NUDGES.find(([x, y]) => !tips.some((tip) => touchesPin(at.x + x, at.y + y, radius, tip.x, tip.y))) ?? [0, 0]
    // `translate` adds to the transform Leaflet uses to place the marker, so the two never fight.
    element.style.translate = dx || dy ? `${dx}px ${dy}px` : ''
  }
}

export interface MapMarker {
  // A region group opens into its areas and cases; an area is one published hotspot area (centre and radius); a
  // case pin marks the ~1 km grid cell of one or more cases sent to a person.
  kind: 'region' | 'area' | 'case'
  id: string
  count: number
  centre: Point
  label: string
  radiusM?: number
  // Regions only: how many cases sent to a person are in the region, shown beside the report count.
  badge?: number
  // Areas only, as in the mobile app: shading from intensity, count colour from the main issue group.
  intensity?: number
  color?: string
  selected?: boolean
}

export interface MapFocus {
  // No points means the whole country.
  points: Point[]
  maxZoom: number
}

export interface HotspotMapCanvasProps {
  region: CountryConfig['map_region']
  markers: MapMarker[]
  focus: MapFocus
  onSelect: (marker: Pick<MapMarker, 'kind' | 'id'>) => void
  label: string
  zoomInLabel: string
  zoomOutLabel: string
}

// The one map component: the rest of the console does not depend on Leaflet.
export default function HotspotMapCanvas({ region, markers, focus, onSelect, label, zoomInLabel, zoomOutLabel }: HotspotMapCanvasProps) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const layer = useRef<L.LayerGroup | null>(null)
  const select = useRef(onSelect)
  useEffect(() => { select.current = onSelect })

  useEffect(() => {
    if (!container.current) return
    const instance = L.map(container.current, { scrollWheelZoom: false, zoomControl: false }).fitBounds(countryBounds(region))
    // Drops Leaflet's optional self-credit (its tooltip is English only). The map data credit stays.
    instance.attributionControl?.setPrefix(false)
    L.tileLayer(baseMap.tileUrl, { attribution: baseMap.attribution, maxZoom: baseMap.maxZoom }).addTo(instance)
    layer.current = L.layerGroup().addTo(instance)
    map.current = instance
    return () => { instance.remove(); map.current = null; layer.current = null }
  }, [region])

  // Added separately so its tooltips follow a change of language without rebuilding the map.
  useEffect(() => {
    if (!map.current) return
    const control = L.control.zoom({ zoomInTitle: zoomInLabel, zoomOutTitle: zoomOutLabel }).addTo(map.current)
    return () => { control.remove() }
  }, [region, zoomInLabel, zoomOutLabel])

  useEffect(() => {
    const group = layer.current
    if (!group) return
    group.clearLayers()
    const areaCounts: { marker: L.Marker; centre: Point }[] = []
    for (const item of markers) {
      const { kind, id, count, centre, selected } = item
      const open = () => { select.current({ kind, id }) }
      if (kind === 'area') {
        // Drawn like the mobile Safety Map: coral at the published radius (never smaller than half a grid cell),
        // shaded by intensity, with a thin deep-coral outline. Selection thickens the outline.
        L.circle([centre.lat, centre.lng], {
          radius: item.radiusM ?? 500, color: 'var(--color-coral-deep)', weight: selected ? 3 : 1,
          fillColor: 'var(--color-coral)', fillOpacity: areaFillOpacity(item.intensity ?? 0),
        }).on('click', open).addTo(group)
      }

      // A fixed-size count marker stays visible and keyboard reachable at any zoom. Region groups are a console
      // level the mobile app does not have, so they keep their own plain double ring. Case pins are navy and point
      // at their cell centre.
      const size: [number, number] = kind === 'region' ? [48, 48] : kind === 'case' ? PIN : [AREA_COUNT, AREA_COUNT]
      // A region with cases but no published report area shows its case count alone, in navy like the pins, rather
      // than a "0" that reads as "nothing here".
      const casesOnly = kind === 'region' && count === 0 && Boolean(item.badge)
      const style = kind === 'region' ? `console-district-marker${casesOnly ? ' is-cases-only' : ''}`
        : kind === 'case' ? 'console-case-marker' : 'console-area-marker'
      const badge = kind === 'region' && item.badge && !casesOnly ? `<span class="console-case-badge">${Math.trunc(item.badge)}</span>` : ''
      const shown = casesOnly ? item.badge ?? 0 : count
      const marker = L.marker([centre.lat, centre.lng], {
        title: item.label,
        keyboard: true,
        // Where markers overlap, the selected area and then the larger count stay on top.
        zIndexOffset: selected ? 1_000_000 : (kind === 'case' ? 500_000 : 0) + count * 1000,
        icon: L.divIcon({
          className: `console-count-marker ${style}${selected ? ' is-selected' : ''}`,
          html: kind === 'case'
            ? `<span class="console-pin"><span class="console-marker-count">${Math.trunc(count)}</span></span>`
            : `<span class="console-marker-count">${Math.trunc(shown)}</span>${badge}`,
          iconSize: size,
          // A pin's tip, at the bottom, sits on the cell centre; round markers are centred.
          iconAnchor: kind === 'case' ? [size[0] / 2, size[1]] : [size[0] / 2, size[1] / 2],
        }),
      }).on('click', open).addTo(group)
      if (kind === 'area') areaCounts.push({ marker, centre })
      const element = marker.getElement()
      element?.setAttribute('aria-label', item.label)
      if (item.color) element?.style.setProperty('--marker-color', item.color)
      // Leaflet does not turn Enter or Space into a click, so keyboard users need this to open a marker.
      element?.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return
        event.preventDefault()
        open()
      })
    }

    const instance = map.current
    const pins = markers.filter((item) => item.kind === 'case').map((item) => item.centre)
    if (!instance || !areaCounts.length || !pins.length) return
    const tidy = () => { declutter(instance, areaCounts, pins) }
    tidy()
    instance.on('zoomend', tidy)
    return () => { instance.off('zoomend', tidy) }
  }, [markers, region])

  // A string, so the view only moves when the focus really changes and not on every render.
  const focusKey = JSON.stringify(focus)
  useEffect(() => {
    const { points, maxZoom } = JSON.parse(focusKey) as MapFocus
    const animate = !reducedMotion()
    if (!points.length) map.current?.fitBounds(countryBounds(region), { animate })
    else map.current?.fitBounds(L.latLngBounds(points.map(({ lat, lng }) => [lat, lng])), { animate, maxZoom, padding: [48, 48] })
  }, [focusKey, region])

  return (
    <div className="safety-map relative isolate overflow-hidden rounded-lg border border-line shadow-card">
      <div ref={container} role="region" aria-label={label} className="h-[22rem] w-full sm:h-[32rem]" />
    </div>
  )
}
