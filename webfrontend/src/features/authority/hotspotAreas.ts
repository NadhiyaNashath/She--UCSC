import { type DistrictTotal, type HotspotCell, MIN_HOTSPOT_REPORTS } from '../../services/authority/types'

// A district total can be opened only when it meets the same three-report minimum.
export const isPublished = (total: DistrictTotal) => total.reportCount !== null && total.reportCount >= MIN_HOTSPOT_REPORTS

export interface DistrictGroup {
  districtId: string
  cells: HotspotCell[]
  // Sum of the published cells only. District-only reports are never added to it.
  reportCount: number
}

// Groups published cells for the zoomed-out view. Cells with no district stay on their own.
export function groupByDistrict(cells: HotspotCell[]): { groups: DistrictGroup[]; ungrouped: HotspotCell[] } {
  const groups = new Map<string, DistrictGroup>()
  const ungrouped: HotspotCell[] = []
  for (const cell of cells) {
    if (!cell.districtId) { ungrouped.push(cell); continue }
    const group = groups.get(cell.districtId) ?? { districtId: cell.districtId, cells: [], reportCount: 0 }
    group.cells.push(cell)
    group.reportCount += cell.reportCount
    groups.set(cell.districtId, group)
  }
  return { groups: [...groups.values()].sort((a, b) => b.reportCount - a.reportCount), ungrouped }
}

export interface Point { lat: number; lng: number }

export const centresOf = (cells: HotspotCell[]): Point[] => cells.flatMap((cell) => (cell.centre ? [cell.centre] : []))

// A district's marker sits among its own cells. It never uses an administrative reference point.
export function middleOf(points: Point[]): Point | undefined {
  if (!points.length) return undefined
  return {
    lat: points.reduce((sum, point) => sum + point.lat, 0) / points.length,
    lng: points.reduce((sum, point) => sum + point.lng, 0) / points.length,
  }
}
