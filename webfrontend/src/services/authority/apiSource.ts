import { z } from 'zod'

import { officerAuth } from '../auth/officerAuth'
import { ApiRequestError, apiGet, apiPost } from '../api/client'
import { type AuthoritySource, type CaseStatus, MIN_HOTSPOT_REPORTS } from './types'

// Mirrors project/app/modules/authority/schemas.py as it is today. zod drops every key not listed here, so
// an unexpected field (report text, identity, coordinates) can never reach the screen. Extend these schemas
// only after the backend contract changes.
const scope = { country: z.string(), region: z.string() }

// Only statuses the backend actually returns. Add new ones here when it does; unknown values fail loudly.
const backendStatus: Record<'stub_hold', CaseStatus> = { stub_hold: 'hold' }

const caseSchema = z.object({
  ...scope,
  id: z.string().min(1),
  status: z.literal('stub_hold').transform((value) => backendStatus[value]),
  summary: z.string(),
})
const casesSchema = z.object({ stub: z.boolean(), cases: z.array(caseSchema) })

const actionSchema = z
  .object({ ...scope, id: z.string().min(1), case_id: z.string().min(1), reason: z.string() })
  .transform(({ case_id, ...rest }) => ({ ...rest, caseId: case_id }))
const actionsSchema = z.object({ stub: z.boolean(), actions: z.array(actionSchema) })

const cellSchema = z
  .object({ ...scope, cell_id: z.string().min(1), report_count: z.number().int() })
  .transform(({ cell_id, report_count, ...rest }) => ({ ...rest, cellId: cell_id, reportCount: report_count }))
const hotspotsSchema = z.object({ stub: z.boolean(), cells: z.array(cellSchema) })

function parse<Schema extends z.ZodType>(schema: Schema, body: unknown): z.output<Schema> {
  const result = schema.safeParse(body)
  // No parser details: they can quote the response.
  if (!result.success) throw new ApiRequestError(-2)
  return result.data
}

async function get(path: string) {
  return apiGet(path, await officerAuth.getAccessToken())
}

// No query parameters: authority list routes may only ever take limit and cursor, and jurisdiction must come
// from the officer's verified authorization, not from caller-chosen country/region filters.
export function createApiSource(): AuthoritySource {
  return {
    mode: 'api',
    sendsDecision: false,

    async listCases() {
      const { stub, cases } = parse(casesSchema, await get('/authority/cases'))
      return { stub, items: cases }
    },

    async getCase(id) {
      return parse(caseSchema, await get(`/authority/cases/${encodeURIComponent(id)}`))
    },

    async recordAction(target, input) {
      const token = await officerAuth.getAccessToken()
      // ActionRequest forbids extra fields, so the decision cannot be sent yet.
      const body = await apiPost(`/authority/cases/${encodeURIComponent(target.id)}/actions`, token, {
        country: target.country,
        region: target.region,
        reason: input.reason,
      })
      const action = parse(actionSchema, body)
      const stub = (body as { stub?: unknown }).stub === true
      return { action, stored: !stub }
    },

    async getHotspots() {
      const { stub, cells } = parse(hotspotsSchema, await get('/authority/hotspots'))
      // The backend enforces the minimum; dropping smaller cells here too means a fault cannot publish one.
      return { stub, cells: cells.filter((cell) => cell.reportCount >= MIN_HOTSPOT_REPORTS), districtTotals: null }
    },

    // The backend has no route for this yet, so nothing is requested.
    async getCellDetail() { return null },

    async listActions() {
      const { stub, actions } = parse(actionsSchema, await get('/authority/actions'))
      return { stub, items: actions }
    },
  }
}
