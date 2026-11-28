import 'leaflet/dist/leaflet.css'

import L from 'leaflet'
import { useEffect, useRef } from 'react'

import { baseMap } from '../../../config/maps'
import type { CountryConfig } from '../../../services/api/countries'
import { bandFor } from '../activity'
import type { Point } from '../hotspotAreas'

const KM_PER_DEGREE = 111.32

// An approximate square for the published grid cell, drawn around its centre.
function cellBounds({ lat, lng }: Point, sizeKm: number): L.LatLngBoundsExpression {
  const halfLat = sizeKm / 2 / KM_PER_DEGREE
  const halfLng = halfLat / Math.cos((lat * Math.PI) / 180)
  return [[lat - halfLat, lng - halfLng], [lat + halfLat, lng + halfLng]]
}

// The whole country, from its configured bounds, so it fits a phone as well as a wide screen.
function countryBounds({ bounding_box: box }: CountryConfig['map_region']): L.LatLngBoundsExpression {
  return [[box.south, box.west], [box.north, box.east]]
}

const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

export interface MapMarker {
  // A district group opens into its cells; a cell is one published grid square.
  kind: 'district' | 'cell'
  id: string
  count: number
  centre: Point
  label: string
  sizeKm?: number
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
    for (const item of markers) {
      const { kind, id, count, centre, selected } = item
      const open = () => { select.current({ kind, id }) }
      const band = bandFor(count)
      if (kind === 'cell') {
        L.rectangle(cellBounds(centre, item.sizeKm ?? 1), {
          color: 'var(--color-navy)', weight: selected ? 4 : 2, fillColor: band.color, fillOpacity: 0.55,
        }).on('click', open).addTo(group)
      }

      // A fixed-size count marker stays visible and keyboard reachable at any zoom. Activity shading is
      // defined per cell, so district groups are drawn plain.
      const size = kind === 'district' ? 48 : 36
      const style = kind === 'district' ? 'console-district-marker' : `console-cell-marker-${band.key}`
      const marker = L.marker([centre.lat, centre.lng], {
        title: item.label,
        keyboard: true,
        // Where markers overlap, the selected cell and then the larger count stay on top.
        zIndexOffset: selected ? 1_000_000 : count * 1000,
        icon: L.divIcon({
          className: `console-count-marker ${style}${selected ? ' is-selected' : ''}`,
          html: String(Math.trunc(count)),
          iconSize: [size, size],
        }),
      }).on('click', open).addTo(group)
      const element = marker.getElement()
      element?.setAttribute('aria-label', item.label)
      // Leaflet does not turn Enter or Space into a click, so keyboard users need this to open a marker.
      element?.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return
        event.preventDefault()
        open()
      })
    }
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
