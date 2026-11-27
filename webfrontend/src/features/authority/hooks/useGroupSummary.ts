import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'

import type { DistrictGroup } from '../hotspotAreas'

export function useGroupSummary() {
  const { t } = useTranslation('console')
  return useCallback((group: DistrictGroup) =>
    `${t('map.reportCount', { count: group.reportCount })} · ${t('map.cellCount', { count: group.cells.length })}`, [t])
}
