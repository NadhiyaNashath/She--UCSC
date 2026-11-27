import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { parseEnvironment } from '../config/env'
import { createApiSource } from '../services/authority/apiSource'
import { fakeAuth, fakeSession, resetFakeAuth } from './fakeSupabase'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))

// The shapes project/app/modules/authority returns today.
const scope = { country: 'lk', region: 'stub-region', stub: true }
const stubCase = { ...scope, id: 'stub-case', status: 'stub_hold', summary: 'STUB: fictional redacted case.' }
const stubAction = { ...scope, id: 'stub-action', case_id: 'stub-case', reason: 'STUB: fictional action reason.' }

function respond(body: unknown, status = 200) {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
const lastCall = (mock: ReturnType<typeof respond>) => mock.mock.calls[0] as unknown as [string, RequestInit]

beforeEach(() => { resetFakeAuth(); fakeAuth.session = fakeSession('officer') })
afterEach(() => { vi.unstubAllGlobals() })

describe('authority API source', () => {
  it('lists cases with a bearer token and no query parameters, dropping unlisted fields', async () => {
    const fetchMock = respond({ stub: true, cases: [{ ...stubCase, raw_text: 'must not pass', lat: 6.9 }] })
    const { items, stub } = await createApiSource().listCases()
    const [url, init] = lastCall(fetchMock)
    expect(url).toBe('http://api.test/authority/cases')
    expect(init.headers).toHaveProperty('Authorization', 'Bearer fictional.access.token')
    expect(stub).toBe(true)
    expect(items).toEqual([{ country: 'lk', region: 'stub-region', id: 'stub-case', status: 'hold', summary: stubCase.summary }])
  })

  it('posts only the fields ActionRequest accepts and does not claim a stub action was stored', async () => {
    const fetchMock = respond(stubAction)
    const source = createApiSource()
    const target = { country: 'lk', region: 'stub-region', id: 'stub-case', status: 'hold' as const, summary: '' }
    const result = await source.recordAction(target, { decision: 'confirm', reason: 'Fictional reason.' })
    const [url, init] = lastCall(fetchMock)
    expect(url).toBe('http://api.test/authority/cases/stub-case/actions')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ country: 'lk', region: 'stub-region', reason: 'Fictional reason.' })
    expect(source.sendsDecision).toBe(false)
    expect(result.stored).toBe(false)
  })

  it('never publishes a hotspot cell under three reports', async () => {
    respond({ stub: true, cells: [{ ...scope, cell_id: 'a', report_count: 2 }, { ...scope, cell_id: 'b', report_count: 3 }] })
    const overview = await createApiSource().getHotspots()
    expect(overview.cells.map((cell) => cell.cellId)).toEqual(['b'])
    expect(overview.districtTotals).toBeNull()
  })

  it('has no cell breakdown to offer and makes no request for one', async () => {
    const fetchMock = respond({})
    expect(await createApiSource().getCellDetail('a')).toBeNull()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('does not invent who or when for a log entry, and rejects unexpected shapes', async () => {
    respond({ stub: true, actions: [stubAction] })
    const [entry] = (await createApiSource().listActions()).items
    expect(entry).not.toHaveProperty('officer')
    expect(entry).not.toHaveProperty('decision')
    respond({ unexpected: true })
    await expect(createApiSource().listCases()).rejects.toMatchObject({ status: -2 })
  })
})

describe('console data mode', () => {
  it('defaults to sample data and refuses a misspelt mode', () => {
    expect(parseEnvironment({}).dataMode).toBe('mock')
    expect(parseEnvironment({ VITE_DATA_MODE: 'api' }).dataMode).toBe('api')
    expect(() => parseEnvironment({ VITE_DATA_MODE: 'live' })).toThrow(/VITE_DATA_MODE/)
  })
})
