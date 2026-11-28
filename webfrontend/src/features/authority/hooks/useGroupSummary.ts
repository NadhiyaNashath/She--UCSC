import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'

import type { RegionGroup } from '../hotspotAreas'

export function useGroupSummary() {
  const { t } = useTranslation('console')
  return useCallback((group: RegionGroup) =>
    `${t('map.reportCount', { count: group.reportCount })} · ${t('map.areaCount', { count: group.areas.length })}`, [t])
}
