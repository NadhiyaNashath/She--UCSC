import { type AuthorityCase, type DistrictTotal, type HotspotArea, MIN_HOTSPOT_REPORTS } from '../../services/authority/types'

// A district total is shown only when it meets the same three-report minimum as a map area.
export const isPublished = (total: DistrictTotal) => total.reportCount !== null && total.reportCount >= MIN_HOTSPOT_REPORTS

export interface Point { lat: number; lng: number }

// Cases sent to a person, pinned at the centre of their ~1 km grid cell (every report in the cell shares it).
// Cases in the same cell share one pin. District-only cases have no point and are never pinned.
export interface CasePin {
  id: string // the grid cell id: used in the address only, never shown
  region: string
  centre: Point
  cases: AuthorityCase[]
}

export function casePins(cases: AuthorityCase[]): CasePin[] {
  const pins = new Map<string, CasePin>()
  for (const item of cases) {
    if (item.area?.kind !== 'coarse_point' || !item.area.centre) continue
    const pin = pins.get(item.area.gridId) ?? { id: item.area.gridId, region: item.region, centre: item.area.centre, cases: [] }
    pin.cases.push(item)
    pins.set(item.area.gridId, pin)
  }
  return [...pins.values()].sort((a, b) => b.cases.length - a.cases.length || a.id.localeCompare(b.id))
}

const EARTH_RADIUS_M = 6_371_008.8
function distanceM(a: Point, b: Point): number {
  const rad = (value: number) => (value * Math.PI) / 180
  const h = Math.sin(rad(b.lat - a.lat) / 2) ** 2
    + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(rad(b.lng - a.lng) / 2) ** 2
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(h))
}

// Cases whose grid cell centre lies inside a published area. Areas are built from those same cell centres, so a
// case counted in an area falls within its radius.
export const casesInArea = (area: HotspotArea, pins: CasePin[]): AuthorityCase[] =>
  pins.filter((pin) => distanceM(pin.centre, area.centre) <= area.radiusM).flatMap((pin) => pin.cases)

// One province on the zoomed-out map: every case sent to a person there, placed among its own cases. District-only
// cases count at their district's reference point; they never get a pin of their own.
export interface ProvinceGroup {
  region: string
  cases: AuthorityCase[]
  pins: CasePin[]
  centre?: Point
}

export function provinceGroups(cases: AuthorityCase[], districtCentre: (id: string) => Point | undefined): ProvinceGroup[] {
  const groups = new Map<string, AuthorityCase[]>()
  for (const item of cases) groups.set(item.region, [...(groups.get(item.region) ?? []), item])
  return [...groups.entries()].map(([region, items]) => {
    const points = items.flatMap((item) => {
      if (item.area?.kind === 'coarse_point' && item.area.centre) return [item.area.centre]
      const centre = item.area?.kind === 'district' ? districtCentre(item.area.districtId) : undefined
      return centre ? [centre] : []
    })
    const centre = points.length ? {
      lat: points.reduce((sum, point) => sum + point.lat, 0) / points.length,
      lng: points.reduce((sum, point) => sum + point.lng, 0) / points.length,
    } : undefined
    return { region, cases: items, pins: casePins(items), centre }
  }).sort((a, b) => b.cases.length - a.cases.length || a.region.localeCompare(b.region))
}
