import { ApiRequestError } from '../api/client'
import { actionTranslations, caseTranslations } from './fixtureTranslations'
import { sampleActions, sampleCases, sampleCellDetails, sampleCells, sampleDistrictTotals } from './fixtures'
import { type AuthorityAction, type AuthoritySource, type CaseStatus, MIN_HOTSPOT_REPORTS, type OfficerDecision, isClosed } from './types'

const statusAfter: Record<OfficerDecision, CaseStatus> = {
  confirm: 'confirmed',
  dismiss: 'dismissed',
  request_info: 'info_requested',
}

// In-memory only. One instance lives as long as the open console, so nothing survives logout or a reload.
export function createMockSource(officerName: string, now: () => Date = () => new Date()): AuthoritySource {
  const cases = structuredClone(sampleCases).map((item) => ({ ...item, translations: caseTranslations[item.id] }))
  const actions: AuthorityAction[] = structuredClone(sampleActions)
    .map((item) => ({ ...item, translations: actionTranslations[item.id] }))
  let sequence = actions.length

  const find = (id: string) => {
    const match = cases.find((item) => item.id === id)
    if (!match) throw new ApiRequestError(404)
    return match
  }

  return {
    mode: 'mock',
    sendsDecision: true,
    async listCases() { return { stub: true, items: structuredClone(cases) } },
    async getCase(id) { return structuredClone(find(id)) },

    async recordAction(target, input) {
      const match = find(target.id)
      const reason = input.reason.trim()
      if (!reason) throw new ApiRequestError(422)
      if (isClosed(match.status)) throw new ApiRequestError(409)
      match.status = statusAfter[input.decision]
      sequence += 1
      const action = {
        id: `SAMPLE-ACT-${sequence}`, caseId: match.id, country: match.country, region: match.region,
        decision: input.decision, reason, officer: officerName, recordedAt: now().toISOString(),
      }
      // Append-only, newest first. There is no edit or delete.
      actions.unshift(action)
      return { action: { ...action }, stored: false }
    },

    async getHotspots() {
      return { stub: true, cells: structuredClone(sampleCells), districtTotals: structuredClone(sampleDistrictTotals) }
    },
    async getCellDetail(cellId) {
      const cell = sampleCells.find((item) => item.cellId === cellId)
      // A cell under the minimum is not published, so it has no breakdown either.
      if (!cell || cell.reportCount < MIN_HOTSPOT_REPORTS) throw new ApiRequestError(404)
      const detail = sampleCellDetails[cellId]
      return detail ? { cellId, reportCount: cell.reportCount, ...structuredClone(detail) } : null
    },
    async listActions() { return { stub: true, items: structuredClone(actions) } },
  }
}
