import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'

import type { RegionGroup } from '../hotspotAreas'

// Reports (in published areas) and cases are different things, so both are always named.
export function useGroupSummary() {
  const { t } = useTranslation('console')
  return useCallback((group: RegionGroup) => [
    t('map.reportCount', { count: group.reportCount }),
    t('map.areaCount', { count: group.areas.length }),
    t('map.caseCount', { count: group.cases.length }),
  ].join(' · '), [t])
}
