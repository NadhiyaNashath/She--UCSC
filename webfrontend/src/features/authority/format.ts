import { useCallback, useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import type { AuthorityCase, CaseArea } from '../../services/authority/types'
import { useConsole } from './consoleContext'

const titleCase = (id: string) => id.split('_').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ')

export function useFormat() {
  const { t, i18n } = useTranslation('console')
  const { country } = useConsole()
  const districts = country.data?.districts

  const dateTime = useMemo(() => new Intl.DateTimeFormat(i18n.language, {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
  }), [i18n.language])
  // A calendar date has no time zone; formatting it as UTC keeps the same day everywhere.
  const calendarDate = useMemo(() => new Intl.DateTimeFormat(i18n.language, {
    year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC',
  }), [i18n.language])

  const timestamp = useCallback((value: string | undefined) => {
    if (!value) return t('notProvided')
    const date = new Date(value)
    return Number.isNaN(date.getTime()) ? t('notProvided') : dateTime.format(date)
  }, [dateTime, t])

  // District names come from the country configuration, in the interface language where it has one.
  const district = useCallback((id: string) => {
    const names = districts?.[id]?.names
    return names?.[i18n.language] ?? names?.en ?? titleCase(id)
  }, [districts, i18n.language])

  const area = useCallback((value: CaseArea | undefined) => {
    if (!value) return t('notProvided')
    if (value.kind === 'district') return t('area.districtOnly', { district: district(value.districtId) })
    return value.districtId
      ? t('area.cellInDistrict', { district: district(value.districtId), cell: value.gridId })
      : t('area.cell', { cell: value.gridId })
  }, [district, t])

  const when = useCallback((item: AuthorityCase) => {
    if (!item.period && !item.incidentDate) return t('notProvided')
    const period = t(`periods.${item.period ?? 'unknown'}`)
    if (!item.incidentDate) return period
    return `${calendarDate.format(new Date(`${item.incidentDate}T00:00:00Z`))} · ${period}`
  }, [calendarDate, t])

  return { timestamp, district, area, when }
}
