import { z } from 'zod'

import { env } from '../../config/env'
import { apiGet, apiPost } from '../api/client'
import { officerAuth } from '../auth/officerAuth'

const pattern = z.object({
  id: z.uuid(), reference_code: z.string(), country: z.string(), region: z.string(), grid_id: z.string(),
  incident_type: z.string(), event_count: z.number().int().nonnegative(), report_count: z.number().int().nonnegative(),
  date_count: z.number().int().nonnegative(), first_date: z.string().nullable(), last_date: z.string().nullable(),
  status: z.enum(['awaiting_review', 'info_requested', 'confirmed', 'dismissed', 'closed']),
  priority: z.enum(['standard', 'high']), qualifies: z.boolean(), signature: z.string(), updated_at: z.string(),
})
const detail = pattern.extend({
  reports: z.array(z.object({
    report_id: z.uuid(), reference_code: z.string(), incident_date: z.string().nullable(), time_period: z.string(),
    severity: z.string().nullable(), summary: z.string().nullable(), case_id: z.uuid().nullable(),
    eligible: z.boolean(), event_key: z.string().nullable(), excluded: z.boolean(),
  })),
  actions: z.array(z.object({ action: z.string(), reason: z.string(), recorded_at: z.string() })),
  reports_next_cursor: z.string().nullable(),
})
export type Pattern = z.infer<typeof pattern>
export type PatternDetail = z.infer<typeof detail>
export type PatternAction = 'confirm' | 'dismiss' | 'request_info' | 'close' | 'reopen' | 'exclude_report'
  | 'restore_report' | 'same_event' | 'separate_event' | 'raise_priority'
export interface ActionInput {
  action: PatternAction
  reason: string
  signature: string
  report_id?: string
  target_report_id?: string
}

export async function listPatterns(cursor?: string) {
  if (env.dataMode === 'mock') return { items: [], next_cursor: null }
  return z.object({ items: z.array(pattern), next_cursor: z.string().nullable() }).parse(await apiGet(
    `/authority/patterns?limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`, await officerAuth.getAccessToken()))
}
export async function getPattern(id: string, cursor?: string) {
  return detail.parse(await apiGet(`/authority/patterns/${encodeURIComponent(id)}${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''}`,
    await officerAuth.getAccessToken()))
}
export async function actPattern(id: string, input: ActionInput, key: string) {
  return detail.parse(await apiPost(`/authority/patterns/${encodeURIComponent(id)}/actions`,
    await officerAuth.getAccessToken(), input, { 'Idempotency-Key': key }))
}
