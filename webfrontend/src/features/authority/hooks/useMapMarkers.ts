import { useCallback, useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import type { HotspotCell } from '../../../services/authority/types'
import type { MapMarker } from '../components/HotspotMapCanvas'
import { useFormat } from '../format'
import { type DistrictGroup, centresOf, middleOf } from '../hotspotAreas'
import { useGroupSummary } from './useGroupSummary'

export function useCellNames() {
  const { t } = useTranslation('console')
  const { district } = useFormat()
  const cellName = useCallback((item: HotspotCell) => t('area.cell', { cell: item.cellId }), [t])
  const fullCellName = useCallback((item: HotspotCell) => (item.districtId
    ? t('area.cellInDistrict', { district: district(item.districtId), cell: item.cellId })
    : cellName(item)), [cellName, district, t])
  return { cellName, fullCellName }
}

// What the map draws at each level: district groups, one district's cells, or an open cell with no district.
// Memoised so the markers are only redrawn when what they show changes.
export function useMapMarkers(
  cells: HotspotCell[],
  groups: DistrictGroup[],
  ungrouped: HotspotCell[],
  openDistrict: string | undefined,
  openCell: string | undefined,
): MapMarker[] {
  const { t } = useTranslation('console')
  const { district } = useFormat()
  const { fullCellName } = useCellNames()
  const summary = useGroupSummary()

  return useMemo(() => {
    const cellMarker = (item: HotspotCell): MapMarker[] => (item.centre ? [{
      kind: 'cell', id: item.cellId, count: item.reportCount, centre: item.centre, sizeKm: item.gridSizeKm,
      selected: item.cellId === openCell,
      label: t('map.cellMarkerLabel', { name: fullCellName(item), count: item.reportCount }),
    }] : [])
    const opened = groups.find((item) => item.districtId === openDistrict)
    if (opened) return opened.cells.flatMap(cellMarker)
    if (openCell) return cells.filter((item) => item.cellId === openCell).flatMap(cellMarker)
    const districts = groups.flatMap((item): MapMarker[] => {
      const centre = middleOf(centresOf(item.cells))
      return centre ? [{
        kind: 'district', id: item.districtId, count: item.reportCount, centre,
        label: t('map.districtMarkerLabel', { name: district(item.districtId), summary: summary(item) }),
      }] : []
    })
    return [...districts, ...ungrouped.flatMap(cellMarker)]
  }, [cells, groups, ungrouped, openDistrict, openCell, fullCellName, district, summary, t])
}
