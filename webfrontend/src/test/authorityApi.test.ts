import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { parseEnvironment } from '../config/env'
import { createApiSource } from '../services/authority/apiSource'
import { fakeAuth, fakeSession, resetFakeAuth } from './fakeSupabase'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))

// Fictional responses in the shape of project/app/modules/authority/schemas.py.
const CASE = '00000000-0000-4000-8000-0000000000c1'
const caseBody = {
  id: CASE, reference_code: 'SS-FICT0001', country: 'lk', region: 'western', status: 'open', priority: 'high',
  reason: 'red_flag', analysis: 'completed', incident_type: 'stalking', severity: 'high', confidence: 0.82,
  red_flags: ['in_danger_now'], missing_details: ['time'], summary: 'Fictional summary.', subject: 'me',
  area: { kind: 'coarse_point', grid_id: 'grid-1', centre: { lat: 6.9335, lng: 79.8505 } }, time_period: 'night', incident_date: '2026-11-20',
  received_at: '2026-11-21T10:00:00Z', language: 'en', escalated_at: '2026-11-21T10:05:00Z', updated_at: '2026-11-21T10:05:00Z',
  in_jurisdiction: true,
}
const actionBody = {
  id: '00000000-0000-4000-8000-0000000000e1', case_id: CASE, reference_code: 'SS-FICT0001', country: 'lk',
  region: 'western', decision: 'confirm',
  reason: 'Called [PHONE_1].', officer: 'officer@example.invalid', recorded_at: '2026-11-22T08:00:00Z',
}

function respond(...bodies: unknown[]) {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(bodies.shift()), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
const call = (mock: ReturnType<typeof respond>, index = 0) => mock.mock.calls[index] as unknown as [string, RequestInit]

beforeEach(() => { resetFakeAuth(); fakeAuth.session = fakeSession('officer') })
afterEach(() => { vi.unstubAllGlobals() })

describe('authority API source', () => {
  it('loads every page with only limit and cursor, and drops fields it does not know', async () => {
    const fetchMock = respond(
      { stub: false, cases: [{ ...caseBody, english_text: 'must not pass' }], next_cursor: 'opaque-1' },
      { stub: false, cases: [{ ...caseBody, id: 'second', area: null }], next_cursor: null },
    )
    const { items, truncated } = await createApiSource().listCases()
    expect(call(fetchMock)[0]).toBe('http://api.test/authority/cases?limit=100')
    expect(call(fetchMock, 1)[0]).toBe('http://api.test/authority/cases?limit=100&cursor=opaque-1')
    expect(call(fetchMock)[1].headers).toHaveProperty('Authorization', 'Bearer fictional.access.token')
    expect(truncated).toBe(false)
    expect(items[0]).toMatchObject({
      id: CASE, referenceCode: 'SS-FICT0001', incidentType: 'stalking', reason: 'red_flag', priority: 'high',
      redFlags: ['in_danger_now'], missingDetails: ['time'], confidence: 0.82,
      area: { kind: 'coarse_point', gridId: 'grid-1', centre: { lat: 6.9335, lng: 79.8505 } },
    })
    expect(items[0]).not.toHaveProperty('english_text')
  })

  it('keeps a case whose analysis failed, without inventing a summary or type', async () => {
    respond({ stub: false, next_cursor: null, cases: [{
      ...caseBody, reason: 'analysis_failed', analysis: 'failed', priority: 'standard', incident_type: null,
      severity: null, confidence: null, red_flags: [], missing_details: [], summary: null,
    }] })
    const [item] = (await createApiSource().listCases()).items
    expect(item).toMatchObject({ analysis: 'failed', reason: 'analysis_failed' })
    expect(item.summary).toBeUndefined()
    expect(item.incidentType).toBeUndefined()
  })

  it('refuses a case vocabulary the backend does not use', async () => {
    respond({ stub: false, next_cursor: null, cases: [{ ...caseBody, incident_type: 'following' }] })
    await expect(createApiSource().listCases()).rejects.toMatchObject({ status: -2 })
  })

  it('reads the whole-country view from its own fixed route and keeps the outside-area flag', async () => {
    const fetchMock = respond({ stub: false, cases: [{ ...caseBody, region: 'uva', in_jurisdiction: false }], next_cursor: null })
    const { items } = await createApiSource().listCases('all')
    expect(call(fetchMock)[0]).toBe('http://api.test/authority/all/cases?limit=100')
    expect(items[0]).toMatchObject({ region: 'uva', inJurisdiction: false })
  })

  it('stops at the list limit and says so', async () => {
    const page = { stub: false, actions: Array.from({ length: 100 }, () => actionBody), next_cursor: 'more' }
    const fetchMock = respond(page, page, page, page, page)
    const { items, truncated } = await createApiSource().listActions()
    expect(fetchMock).toHaveBeenCalledTimes(5)
    expect(items).toHaveLength(500)
    expect(truncated).toBe(true)
  })

  it('posts the decision and reason only, with the idempotency key, and reports it as stored', async () => {
    const fetchMock = respond({ ...actionBody, stub: false, case_status: 'confirmed', replayed: false })
    const target = { country: 'lk', region: 'western', id: CASE, status: 'open' as const }
    const result = await createApiSource().recordAction(target, { decision: 'confirm', reason: 'Fictional.', idempotencyKey: 'key-1' })
    const [url, init] = call(fetchMock)
    expect(url).toBe(`http://api.test/authority/cases/${CASE}/actions`)
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ decision: 'confirm', reason: 'Fictional.' })
    expect(init.headers).toHaveProperty('Idempotency-Key', 'key-1')
    expect(result).toMatchObject({
      stored: true, action: { decision: 'confirm', officer: 'officer@example.invalid', referenceCode: 'SS-FICT0001' },
    })
  })

  it('reads consented identity and history from the case detail', async () => {
    respond({ ...caseBody, identity: { state: 'shared', name: null, email: 'reporter@example.invalid' }, actions: [actionBody] })
    const item = await createApiSource().getCase(CASE)
    expect(item.identity).toEqual({ state: 'shared', email: 'reporter@example.invalid' })
  })

  it('reads the published hotspot areas and never shows a count under three', async () => {
    const body = {
      stub: false, scope: 'mine', window_days: 30,
      areas: [{ country: 'lk', region: 'western', id: 'western/hotspot-1', report_count: 5, centre: { lat: 6.9, lng: 79.8 },
        radius_m: 650, intensity: 0.7, incident_categories: ['UNWANTED_FOLLOWING'], safety_concerns: [], in_jurisdiction: true }],
      district_totals: [{ country: 'lk', region: 'western', district_id: 'gampaha', report_count: 4, in_jurisdiction: true }],
    }
    const fetchMock = respond(body)
    expect(await createApiSource().getHotspots()).toEqual({
      stub: false, windowDays: 30,
      areas: [{ id: 'western/hotspot-1', country: 'lk', region: 'western', reportCount: 5, centre: { lat: 6.9, lng: 79.8 },
        radiusM: 650, intensity: 0.7, incidentCategories: ['UNWANTED_FOLLOWING'], safetyConcerns: [], inJurisdiction: true }],
      districtTotals: [{ districtId: 'gampaha', region: 'western', reportCount: 4, inJurisdiction: true }],
    })
    expect(call(fetchMock)[0]).toBe('http://api.test/authority/hotspots')
    const wide = respond({ ...body, scope: 'all' })
    await createApiSource().getHotspots('all')
    expect(call(wide)[0]).toBe('http://api.test/authority/all/hotspots')
    respond({ ...body, areas: [{ ...body.areas[0], report_count: 2 }] })
    await expect(createApiSource().getHotspots()).rejects.toMatchObject({ status: -2 })
  })

  it('rejects anything marked as placeholder data or shaped unexpectedly', async () => {
    respond({ stub: true, cases: [], next_cursor: null })
    await expect(createApiSource().listCases()).rejects.toMatchObject({ status: -2 })
    respond({ unexpected: true })
    await expect(createApiSource().listActions()).rejects.toMatchObject({ status: -2 })
  })
})

describe('console data mode', () => {
  it('defaults to real data and refuses a misspelt mode', () => {
    expect(parseEnvironment({}).dataMode).toBe('api')
    expect(parseEnvironment({ VITE_DATA_MODE: ' ' }).dataMode).toBe('api')
    expect(parseEnvironment({ VITE_DATA_MODE: 'mock' }).dataMode).toBe('mock')
    expect(() => parseEnvironment({ VITE_DATA_MODE: 'live' })).toThrow(/VITE_DATA_MODE/)
  })
})
