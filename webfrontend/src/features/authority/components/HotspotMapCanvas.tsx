import 'leaflet/dist/leaflet.css'

import L from 'leaflet'
import { useEffect, useRef } from 'react'

import { baseMap } from '../../../config/maps'
import type { CountryConfig } from '../../../services/api/countries'
import type { Point } from '../hotspotAreas'
import { areaFillOpacity } from '../issueTypes'

// Province bubbles carry each province's number of cases. An open province shows its cases as pins at their ~1 km
// cells, over the shaded report areas travellers also see on the mobile Safety Map.
export interface MapRegion { id: string; centre: Point; count: number; label: string }
export interface MapArea { id: string; centre: Point; radiusM: number; intensity: number; label: string }
export interface MapPin { id: string; centre: Point; count: number; label: string }

export type MapSelection = { kind: 'region' | 'area' | 'pin'; id: string }

export interface MapFocus {
  // The map moves whenever the key changes, for example when a province is opened or closed.
  key: string
  // No points means the whole country.
  points: Point[]
  maxZoom: number
}

export interface HotspotMapCanvasProps {
  region: CountryConfig['map_region']
  regions: MapRegion[]
  areas: MapArea[]
  pins: MapPin[]
  selected?: MapSelection
  focus: MapFocus
  onSelect: (selection: MapSelection) => void
  label: string
  zoomInLabel: string
  zoomOutLabel: string
}

function countryBounds({ bounding_box: box }: CountryConfig['map_region']): L.LatLngBounds {
  return L.latLngBounds([box.south, box.west], [box.north, box.east])
}

const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

const PIN: [number, number] = [34, 42]
const BUBBLE = 52

// The one map component: the rest of the console does not depend on Leaflet.
export default function HotspotMapCanvas({
  region, regions, areas, pins, selected, focus, onSelect, label, zoomInLabel, zoomOutLabel,
}: HotspotMapCanvasProps) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const layer = useRef<L.LayerGroup | null>(null)
  const select = useRef(onSelect)
  // The focus key last applied to the current map instance.
  const applied = useRef<string | null>(null)
  useEffect(() => { select.current = onSelect })

  useEffect(() => {
    if (!container.current) return
    const bounds = countryBounds(region)
    const instance = L.map(container.current, { zoomControl: false }).fitBounds(bounds)
    // The officer can look around the country, not wander off across the region.
    instance.setMinZoom(instance.getBoundsZoom(bounds))
    instance.setMaxBounds(bounds.pad(0.5))
    // Drops Leaflet's optional self-credit (its tooltip is English only). The map data credit stays.
    instance.attributionControl?.setPrefix(false)
    L.tileLayer(baseMap.tileUrl, { attribution: baseMap.attribution, maxZoom: baseMap.maxZoom }).addTo(instance)
    layer.current = L.layerGroup().addTo(instance)
    map.current = instance
    applied.current = null
    return () => { instance.remove(); map.current = null; layer.current = null }
  }, [region])

  // Added separately so its tooltips follow a change of language without rebuilding the map.
  useEffect(() => {
    if (!map.current) return
    const control = L.control.zoom({ zoomInTitle: zoomInLabel, zoomOutTitle: zoomOutLabel }).addTo(map.current)
    return () => { control.remove() }
  }, [region, zoomInLabel, zoomOutLabel])

  // Moves the map when the level changes (the country, a province, a pin), and only then.
  const focusKey = focus.key
  const focusPoints = JSON.stringify(focus.points)
  const focusZoom = focus.maxZoom
  useEffect(() => {
    const instance = map.current
    if (!instance || applied.current === focusKey) return
    const animate = applied.current !== null && !reducedMotion()
    applied.current = focusKey
    const points = JSON.parse(focusPoints) as Point[]
    if (!points.length) instance.fitBounds(countryBounds(region), { animate })
    else instance.fitBounds(L.latLngBounds(points.map(({ lat, lng }) => [lat, lng])), { animate, maxZoom: focusZoom, padding: [56, 56] })
  }, [focusKey, focusPoints, focusZoom, region])

  useEffect(() => {
    const target = layer.current
    if (!target) return
    target.clearLayers()

    const marker = (centre: Point, options: {
      className: string; html: string; size: [number, number]; anchor: [number, number]; title: string; z: number; onOpen: () => void
    }) => {
      const added = L.marker([centre.lat, centre.lng], {
        title: options.title,
        keyboard: true,
        zIndexOffset: options.z,
        icon: L.divIcon({ className: options.className, html: options.html, iconSize: options.size, iconAnchor: options.anchor }),
      }).on('click', options.onOpen).addTo(target)
      const element = added.getElement()
      element?.setAttribute('aria-label', options.title)
      // Leaflet does not turn Enter or Space into a click, so keyboard users need this to open a marker.
      element?.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return
        event.preventDefault()
        options.onOpen()
      })
    }
    const is = (kind: MapSelection['kind'], id: string) => selected?.kind === kind && selected.id === id

    // Report areas as on the mobile Safety Map: coral at the published radius, shaded by intensity. No number on the
    // map, so the only numbers there are cases; an area's report count is in its card.
    for (const area of areas) {
      L.circle([area.centre.lat, area.centre.lng], {
        radius: area.radiusM, color: 'var(--color-coral-deep)', weight: is('area', area.id) ? 3 : 1,
        fillColor: 'var(--color-coral)', fillOpacity: areaFillOpacity(area.intensity),
      }).bindTooltip(area.label).on('click', () => { select.current({ kind: 'area', id: area.id }) }).addTo(target)
    }
    for (const item of regions) {
      marker(item.centre, {
        className: `console-count-marker console-region-marker${is('region', item.id) ? ' is-selected' : ''}`,
        html: `<span>${Math.trunc(item.count)}</span>`, size: [BUBBLE, BUBBLE], anchor: [BUBBLE / 2, BUBBLE / 2],
        title: item.label, z: item.count * 1000, onOpen: () => { select.current({ kind: 'region', id: item.id }) },
      })
    }
    for (const pin of pins) {
      const chosen = is('pin', pin.id)
      marker(pin.centre, {
        className: `console-count-marker console-case-marker${chosen ? ' is-selected' : ''}`,
        html: `<span class="console-pin"><span class="console-marker-count">${Math.trunc(pin.count)}</span></span>`,
        // A pin's tip, at the bottom, sits on the cell centre.
        size: PIN, anchor: [PIN[0] / 2, PIN[1]], title: pin.label, z: chosen ? 1_000_000 : 500_000 + pin.count * 1000,
        onOpen: () => { select.current({ kind: 'pin', id: pin.id }) },
      })
    }
  }, [regions, areas, pins, selected, region])

  return (
    <div className="safety-map relative isolate overflow-hidden rounded-lg border border-line shadow-card">
      <div ref={container} role="region" aria-label={label} className="h-[24rem] w-full sm:h-[36rem]" />
    </div>
  )
}
