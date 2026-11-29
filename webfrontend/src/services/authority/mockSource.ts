import { ApiRequestError } from '../api/client'
import { actionTranslations, caseTranslations } from './fixtureTranslations'
import { sampleActions, sampleAreas, sampleCases, sampleDistrictTotals, sampleOfficerRegions } from './fixtures'
import { type AuthorityAction, type AuthoritySource, type CaseStatus, type OfficerDecision, type ViewScope, isClosed } from './types'

const statusAfter: Record<OfficerDecision, CaseStatus> = {
  confirm: 'confirmed',
  dismiss: 'dismissed',
  request_info: 'info_requested',
}

// In-memory only. One instance lives as long as the open console, so nothing survives logout or a reload.
export function createMockSource(officerName: string, now: () => Date = () => new Date()): AuthoritySource {
  const mine = (region: string) => sampleOfficerRegions.includes(region)
  // Like the backend: identity is never given for a case outside the officer's own regions.
  const cases = structuredClone(sampleCases).map((item) => ({
    ...item, translations: caseTranslations[item.id], inJurisdiction: mine(item.region),
    identity: mine(item.region) ? item.identity : { state: 'anonymous' as const },
  }))
  const inScope = (scope: ViewScope | undefined) => <Item extends { region?: string }>(item: Item) =>
    scope === 'all' || (item.region !== undefined && mine(item.region))
  const actions: AuthorityAction[] = structuredClone(sampleActions)
    .map((item) => ({ ...item, translations: actionTranslations[item.id] }))
  let sequence = actions.length
  // Like the backend: the same key sends back the action it already recorded.
  const recorded = new Map<string, AuthorityAction>()

  const find = (id: string) => {
    const match = cases.find((item) => item.id === id)
    if (!match) throw new ApiRequestError(404)
    return match
  }

  return {
    mode: 'mock',
    async listCases(scope) { return { stub: true, items: structuredClone(cases.filter(inScope(scope))) } },
    async getCase(id) { return structuredClone(find(id)) },

    async recordAction(target, input) {
      const match = find(target.id)
      if (!match.inJurisdiction) throw new ApiRequestError(403)
      const earlier = recorded.get(input.idempotencyKey)
      if (earlier) return { action: { ...earlier }, stored: false }
      const reason = input.reason.trim()
      if (!reason) throw new ApiRequestError(422)
      if (isClosed(match.status)) throw new ApiRequestError(409)
      match.status = statusAfter[input.decision]
      sequence += 1
      const action = {
        id: `SAMPLE-ACT-${sequence}`, caseId: match.id, referenceCode: match.referenceCode,
        country: match.country, region: match.region,
        decision: input.decision, reason, officer: officerName, recordedAt: now().toISOString(),
      }
      // Append-only, newest first. There is no edit or delete.
      actions.unshift(action)
      recorded.set(input.idempotencyKey, action)
      return { action: { ...action }, stored: false }
    },

    async getHotspots(scope) {
      const mark = <Item extends { region?: string }>(item: Item) => ({ ...item, inJurisdiction: item.region !== undefined && mine(item.region) })
      return {
        stub: true, windowDays: 30,
        areas: structuredClone(sampleAreas).filter(inScope(scope)).map(mark),
        districtTotals: structuredClone(sampleDistrictTotals).filter(inScope(scope)).map(mark),
      }
    },
    async listActions() { return { stub: true, items: structuredClone(actions.filter((item) => mine(item.region))) } },
    async caseHistory(caseId) { return structuredClone(actions.filter((item) => item.caseId === caseId)) },
  }
}
