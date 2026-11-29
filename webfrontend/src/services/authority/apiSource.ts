import { z } from 'zod'

import { officerAuth } from '../auth/officerAuth'
import { ApiRequestError, apiGet, apiPost } from '../api/client'
import {
  type AuthorityAction, type AuthorityCase, type AuthoritySource, type Listing, MAX_LIST_ITEMS, MIN_HOTSPOT_REPORTS,
} from './types'

// Mirrors project/app/modules/authority/schemas.py (contract: project/docs/authority-api.md). zod drops every
// key not listed here, so an unexpected field (report text, identity, coordinates) can never reach the screen.
const scope = { country: z.string(), region: z.string() }
const live = { stub: z.literal(false) }
const text = z.string().min(1)

const area = z.discriminatedUnion('kind', [
  z.object({ kind: z.literal('district'), district_id: text })
    .transform(({ district_id }) => ({ kind: 'district' as const, districtId: district_id })),
  z.object({ kind: z.literal('coarse_point'), grid_id: text,
    centre: z.object({ lat: z.number().min(-90).max(90), lng: z.number().min(-180).max(180) }) })
    .transform(({ grid_id, centre }) => ({ kind: 'coarse_point' as const, gridId: grid_id, centre })),
])

const caseFields = z.object({
  ...scope,
  id: text,
  reference_code: text,
  status: z.enum(['open', 'in_review', 'info_requested', 'confirmed', 'dismissed']),
  priority: z.enum(['high', 'standard']),
  reason: z.enum(['high_severity', 'red_flag', 'low_confidence', 'unknown_severity', 'analysis_failed',
    'reviewer_disagreement']),
  analysis: z.enum(['pending', 'completed', 'failed']),
  incident_type: z.enum(['verbal_harassment', 'physical_harassment', 'stalking', 'indecent_exposure', 'sexual_assault',
    'assault', 'threat', 'theft', 'unsafe_environment', 'other', 'unknown']).nullable(),
  severity: z.enum(['low', 'medium', 'high', 'unknown']).nullable(),
  confidence: z.number().min(0).max(1).nullable(),
  red_flags: z.array(z.enum(['sexual_violence', 'weapon', 'injury', 'threat_to_life', 'minor_involved',
    'repeated_offender', 'in_danger_now'])),
  missing_details: z.array(z.enum(['time', 'location', 'offender_description', 'what_happened', 'witnesses'])),
  summary: text.nullable(),
  subject: z.enum(['me', 'someone_else']),
  area: area.nullable(),
  time_period: z.enum(['morning', 'afternoon', 'evening', 'night', 'late_night', 'unknown']),
  incident_date: z.string().nullish(),
  received_at: text,
  language: z.enum(['si', 'ta', 'en', 'si_en', 'ta_en', 'unknown']),
  in_jurisdiction: z.boolean(),
})

const toCase = (item: z.output<typeof caseFields>): AuthorityCase => ({
  country: item.country,
  region: item.region,
  id: item.id,
  referenceCode: item.reference_code,
  status: item.status,
  priority: item.priority,
  reason: item.reason,
  analysis: item.analysis,
  summary: item.summary ?? undefined,
  // Null when the analysis failed: shown as "not provided", never guessed.
  incidentType: item.incident_type ?? undefined,
  severity: item.severity ?? undefined,
  confidence: item.confidence ?? undefined,
  redFlags: item.red_flags,
  missingDetails: item.missing_details,
  subject: item.subject,
  area: item.area ?? undefined,
  period: item.time_period,
  incidentDate: item.incident_date ?? undefined,
  receivedAt: item.received_at,
  language: item.language,
  inJurisdiction: item.in_jurisdiction,
})

const actionSchema = z.object({
  ...scope, id: text, case_id: text, reference_code: text, decision: z.enum(['confirm', 'dismiss', 'request_info']),
  reason: text, officer: text, recorded_at: text,
}).transform(({ case_id, reference_code, recorded_at, ...rest }): AuthorityAction => ({
  ...rest, caseId: case_id, referenceCode: reference_code, recordedAt: recorded_at,
}))

const identity = z.discriminatedUnion('state', [
  z.object({ state: z.literal('anonymous') }),
  z.object({ state: z.literal('shared'), name: text.nullish(), email: text })
    .transform(({ name, email }) => ({ state: 'shared' as const, email, ...(name ? { name } : {}) })),
])

const casesPage = z.object({ ...live, cases: z.array(caseFields), next_cursor: z.string().nullable() })
const caseDetail = caseFields.extend({ identity, actions: z.array(actionSchema) })
const actionsPage = z.object({ ...live, actions: z.array(actionSchema), next_cursor: z.string().nullable() })
const actionResult = z.object({ ...live, case_status: z.string(), replayed: z.boolean() })

const count = z.number().int().min(MIN_HOTSPOT_REPORTS)
const hotspotsSchema = z.object({
  ...live,
  scope: z.enum(['mine', 'all']),
  window_days: z.number().int().positive(),
  areas: z.array(z.object({
    ...scope, id: text, report_count: count, in_jurisdiction: z.boolean(),
    centre: z.object({ lat: z.number().min(-90).max(90), lng: z.number().min(-180).max(180) }),
    radius_m: z.number().positive(),
    intensity: z.number().min(0).max(1),
    incident_categories: z.array(text),
    safety_concerns: z.array(text),
  })),
  district_totals: z.array(z.object({ ...scope, district_id: text, report_count: count, in_jurisdiction: z.boolean() })),
})

function parse<Schema extends z.ZodType>(schema: Schema, body: unknown): z.output<Schema> {
  const result = schema.safeParse(body)
  // No parser details: they can quote the response.
  if (!result.success) throw new ApiRequestError(-2)
  return result.data
}

async function get(path: string) {
  return apiGet(path, await officerAuth.getAccessToken())
}

// The only query parameters are limit and cursor (reporting contract section 21). Jurisdiction comes from the
// officer's verified account on the server, never from this client. The whole-country view is its own fixed route.
const prefix = (scope: 'mine' | 'all') => (scope === 'all' ? '/authority/all' : '/authority')
async function loadAll<Item, Page extends { next_cursor: string | null }>(
  path: string, schema: z.ZodType<Page>, items: (page: Page) => Item[],
): Promise<Listing<Item>> {
  const loaded: Item[] = []
  let cursor: string | null = null
  do {
    const query: URLSearchParams = new URLSearchParams({ limit: '100', ...(cursor ? { cursor } : {}) })
    const page: Page = parse(schema, await get(`${path}?${query.toString()}`))
    loaded.push(...items(page))
    cursor = page.next_cursor
  } while (cursor && loaded.length < MAX_LIST_ITEMS)
  return { stub: false, items: loaded, truncated: Boolean(cursor) }
}

export function createApiSource(): AuthoritySource {
  return {
    mode: 'api',

    listCases: (scope = 'mine') => loadAll(`${prefix(scope)}/cases`, casesPage, (page) => page.cases.map(toCase)),

    async getCase(id) {
      const body = parse(caseDetail, await get(`/authority/cases/${encodeURIComponent(id)}`))
      return { ...toCase(body), identity: body.identity }
    },

    async caseHistory(id) {
      return parse(caseDetail, await get(`/authority/cases/${encodeURIComponent(id)}`)).actions
    },

    async recordAction(target, input) {
      const token = await officerAuth.getAccessToken()
      // Scope is not sent: the server takes it from the case and the officer's jurisdiction.
      const body = await apiPost(`/authority/cases/${encodeURIComponent(target.id)}/actions`, token,
        { decision: input.decision, reason: input.reason }, { 'Idempotency-Key': input.idempotencyKey })
      parse(actionResult, body)
      return { action: parse(actionSchema, body), stored: true }
    },

    async getHotspots(scope = 'mine') {
      const body = parse(hotspotsSchema, await get(`${prefix(scope)}/hotspots`))
      return {
        stub: false,
        windowDays: body.window_days,
        areas: body.areas.map((item) => ({
          id: item.id, country: item.country, region: item.region, reportCount: item.report_count,
          centre: item.centre, radiusM: item.radius_m, intensity: item.intensity,
          incidentCategories: item.incident_categories, safetyConcerns: item.safety_concerns,
          inJurisdiction: item.in_jurisdiction,
        })),
        districtTotals: body.district_totals.map((total) => ({
          districtId: total.district_id, region: total.region, reportCount: total.report_count,
          inJurisdiction: total.in_jurisdiction,
        })),
      }
    },

    listActions: () => loadAll('/authority/actions', actionsPage, (page) => page.actions),
  }
}
