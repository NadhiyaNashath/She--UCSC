import { useCallback, useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import type { HotspotArea } from '../../../services/authority/types'
import type { MapMarker } from '../components/HotspotMapCanvas'
import { useFormat } from '../format'
import { type CasePin, type RegionGroup, centresOf, middleOf } from '../hotspotAreas'
import { areaMarkerColor } from '../issueTypes'
import { useGroupSummary } from './useGroupSummary'

// Areas are ranked within their region by the hotspot clustering ("western/hotspot-2" is the second largest).
export function useAreaNames() {
  const { t } = useTranslation('console')
  const { region } = useFormat()
  const areaName = useCallback((item: HotspotArea) => {
    const number = /(\d+)$/.exec(item.id)?.[1]
    return number ? t('area.numbered', { number }) : t('area.unnamed')
  }, [t])
  const fullAreaName = useCallback((item: HotspotArea) =>
    t('area.inRegion', { region: region(item.region), area: areaName(item) }), [areaName, region, t])
  return { areaName, fullAreaName }
}

// What the map draws at each level: region groups (with their case counts), or one region's report areas with its
// case pins on top (the open area or pin selected). Memoised so markers are only redrawn when what they show changes.
export function useMapMarkers(groups: RegionGroup[], openRegion: string | undefined, openArea: string | undefined,
  openPin: string | undefined): MapMarker[] {
  const { t } = useTranslation('console')
  const { region } = useFormat()
  const { fullAreaName } = useAreaNames()
  const summary = useGroupSummary()

  return useMemo(() => {
    const opened = groups.find((item) => item.region === openRegion)
    if (opened) {
      const areas = opened.areas.map((item): MapMarker => ({
        kind: 'area', id: item.id, count: item.reportCount, centre: item.centre, radiusM: item.radiusM,
        intensity: item.intensity, color: areaMarkerColor(item),
        selected: item.id === openArea,
        label: t('map.areaMarkerLabel', { name: fullAreaName(item), count: item.reportCount }),
      }))
      const pins = opened.pins.map((pin: CasePin): MapMarker => ({
        kind: 'case', id: pin.id, count: pin.cases.length, centre: pin.centre, selected: pin.id === openPin,
        label: t('map.caseMarkerLabel', { count: pin.cases.length, cell: pin.id }),
      }))
      return [...areas, ...pins]
    }
    return groups.flatMap((item): MapMarker[] => {
      const centre = middleOf(centresOf(item))
      return centre ? [{
        kind: 'region', id: item.region, count: item.reportCount, badge: item.cases.length, centre,
        label: t('map.regionMarkerLabel', { name: region(item.region), summary: summary(item) }),
      }] : []
    })
  }, [groups, openRegion, openArea, openPin, fullAreaName, region, summary, t])
}
