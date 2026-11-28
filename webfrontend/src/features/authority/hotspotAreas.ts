import { type AuthorityCase, type DistrictTotal, type HotspotArea, MIN_HOTSPOT_REPORTS } from '../../services/authority/types'

// A district total can be opened only when it meets the same three-report minimum.
export const isPublished = (total: DistrictTotal) => total.reportCount !== null && total.reportCount >= MIN_HOTSPOT_REPORTS

export interface Point { lat: number; lng: number }

// Cases sent to a person, pinned at the centre of their ~1 km grid cell (every report in the cell shares it).
// Cases in the same cell share one pin. District-only cases have no point and are never pinned.
export interface CasePin {
  id: string // the grid cell id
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

export interface RegionGroup {
  region: string
  areas: HotspotArea[]
  // Sum of the published areas only. District-only reports are never added to it.
  reportCount: number
  // Every case sent to a person in the region, pinned or not.
  cases: AuthorityCase[]
  pins: CasePin[]
}

// Groups published areas and cases by reporting region (province), for the zoomed-out view. A region with cases but
// no published area is still listed, so its cases can be reached from the map.
export function groupByRegion(areas: HotspotArea[], cases: AuthorityCase[] = []): RegionGroup[] {
  const groups = new Map<string, RegionGroup>()
  const group = (region: string) => {
    const found = groups.get(region) ?? { region, areas: [], reportCount: 0, cases: [], pins: [] }
    groups.set(region, found)
    return found
  }
  for (const area of areas) {
    const found = group(area.region)
    found.areas.push(area)
    found.reportCount += area.reportCount
  }
  for (const item of cases) group(item.region).cases.push(item)
  for (const found of groups.values()) found.pins = casePins(found.cases)
  return [...groups.values()].sort((a, b) => b.reportCount - a.reportCount || b.cases.length - a.cases.length)
}

// Where a region's own marks are: its areas and its case pins.
export const centresOf = (group: Pick<RegionGroup, 'areas' | 'pins'>): Point[] =>
  [...group.areas.map((area) => area.centre), ...group.pins.map((pin) => pin.centre)]

// A region's marker sits among its own marks. It never uses an administrative reference point.
export function middleOf(points: Point[]): Point | undefined {
  if (!points.length) return undefined
  return {
    lat: points.reduce((sum, point) => sum + point.lat, 0) / points.length,
    lng: points.reduce((sum, point) => sum + point.lng, 0) / points.length,
  }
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
