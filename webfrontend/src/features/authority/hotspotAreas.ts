import { type DistrictTotal, type HotspotArea, MIN_HOTSPOT_REPORTS } from '../../services/authority/types'

// A district total can be opened only when it meets the same three-report minimum.
export const isPublished = (total: DistrictTotal) => total.reportCount !== null && total.reportCount >= MIN_HOTSPOT_REPORTS

export interface RegionGroup {
  region: string
  areas: HotspotArea[]
  // Sum of the published areas only. District-only reports are never added to it.
  reportCount: number
}

// Groups published areas by the reporting region (province) they belong to, for the zoomed-out view.
export function groupByRegion(areas: HotspotArea[]): RegionGroup[] {
  const groups = new Map<string, RegionGroup>()
  for (const area of areas) {
    const group = groups.get(area.region) ?? { region: area.region, areas: [], reportCount: 0 }
    group.areas.push(area)
    group.reportCount += area.reportCount
    groups.set(area.region, group)
  }
  return [...groups.values()].sort((a, b) => b.reportCount - a.reportCount)
}

export interface Point { lat: number; lng: number }

export const centresOf = (areas: HotspotArea[]): Point[] => areas.map((area) => area.centre)

// A region's marker sits among its own areas. It never uses an administrative reference point.
export function middleOf(points: Point[]): Point | undefined {
  if (!points.length) return undefined
  return {
    lat: points.reduce((sum, point) => sum + point.lat, 0) / points.length,
    lng: points.reduce((sum, point) => sum + point.lng, 0) / points.length,
  }
}
