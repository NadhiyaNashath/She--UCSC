import { useCallback, useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import type { AuthorityAction, AuthorityCase, CaseArea, Translations } from '../../services/authority/types'
import { useConsole } from './consoleContext'
import { createDateFormats } from './dateFormats'

const titleCase = (id: string) => id.split('_').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ')

export function useFormat() {
  const { t, i18n } = useTranslation('console')
  const { country } = useConsole()
  const districts = country.data?.districts

  const dates = useMemo(() => createDateFormats(i18n.language), [i18n.language])

  const timestamp = useCallback((value: string | undefined) => {
    if (!value) return t('notProvided')
    const date = new Date(value)
    return Number.isNaN(date.getTime()) ? t('notProvided') : dates.dateTime(date)
  }, [dates, t])

  // District names come from the country configuration, in the interface language where it has one.
  const district = useCallback((id: string) => {
    const names = districts?.[id]?.names
    return names?.[i18n.language] ?? names?.en ?? titleCase(id)
  }, [districts, i18n.language])

  // Reporting regions (provinces). Names live in the language files; an unlisted region keeps a readable id.
  const region = useCallback((id: string) => t(`regions.${id}`, { defaultValue: titleCase(id.replace(/-/g, '_')) }), [t])

  // Never a grid cell id: a coarse point is described by its province and the ~1 km it stands for.
  const area = useCallback((value: CaseArea | undefined, regionId: string) => {
    if (!value) return t('notProvided')
    if (value.kind === 'district') return t('area.district', { district: district(value.districtId) })
    return t('area.near', { region: region(regionId) })
  }, [district, region, t])

  const when = useCallback((item: AuthorityCase) => {
    if (!item.period && !item.incidentDate) return t('notProvided')
    const period = t(`periods.${item.period ?? 'unknown'}`)
    if (!item.incidentDate) return period
    return `${dates.calendarDate(new Date(`${item.incidentDate}T00:00:00Z`))} · ${period}`
  }, [dates, t])

  // The record's own text, replaced by its version in the interface language where it has one.
  const localised = useCallback(<Item extends { translations?: Translations<object> }>(item: Item): Item =>
    ({ ...item, ...item.translations?.[i18n.language as 'si' | 'ta'] }), [i18n.language])
  const caseText = useCallback((item: AuthorityCase) => localised(item), [localised])
  const actionText = useCallback((item: AuthorityAction) => localised(item), [localised])

  // Country names live in the language files, because not every browser knows them in every language.
  // A country not listed there keeps its configured name.
  const countryName = useCallback(
    () => (country.data ? t(`countries.${country.data.code.toLowerCase()}`, { defaultValue: country.data.name }) : undefined),
    [country.data, t])

  return { timestamp, district, region, area, when, caseText, actionText, countryName }
}
