import { useCallback, useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import type { HotspotArea } from '../../../services/authority/types'
import type { MapMarker } from '../components/HotspotMapCanvas'
import { useFormat } from '../format'
import { type RegionGroup, centresOf, middleOf } from '../hotspotAreas'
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

// What the map draws at each level: region groups, or one region's areas (with the open one selected).
// Memoised so the markers are only redrawn when what they show changes.
export function useMapMarkers(groups: RegionGroup[], openRegion: string | undefined, openArea: string | undefined): MapMarker[] {
  const { t } = useTranslation('console')
  const { region } = useFormat()
  const { fullAreaName } = useAreaNames()
  const summary = useGroupSummary()

  return useMemo(() => {
    const opened = groups.find((item) => item.region === openRegion)
    if (opened) {
      return opened.areas.map((item): MapMarker => ({
        kind: 'area', id: item.id, count: item.reportCount, centre: item.centre, radiusM: item.radiusM,
        intensity: item.intensity, color: areaMarkerColor(item),
        selected: item.id === openArea,
        label: t('map.areaMarkerLabel', { name: fullAreaName(item), count: item.reportCount }),
      }))
    }
    return groups.flatMap((item): MapMarker[] => {
      const centre = middleOf(centresOf(item.areas))
      return centre ? [{
        kind: 'region', id: item.region, count: item.reportCount, centre,
        label: t('map.regionMarkerLabel', { name: region(item.region), summary: summary(item) }),
      }] : []
    })
  }, [groups, openRegion, openArea, fullAreaName, region, summary, t])
}
