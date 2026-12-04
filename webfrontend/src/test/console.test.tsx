import { fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { areaIssues } from '../features/authority/issueTypes'
import { sampleAreas, sampleCases } from '../services/authority/fixtures'
import { MIN_HOTSPOT_REPORTS } from '../services/authority/types'
import { createMockSource } from '../services/authority/mockSource'
import { OFFICER_ID, fakeAuth, fakeSession, resetFakeAuth } from './fakeSupabase'
import { renderApp } from './renderApp'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))
// Leaflet needs a real layout engine; the map is checked in a browser. This stub shows what it was given.
vi.mock('../features/authority/components/HotspotMapCanvas', () => ({
  default: ({ regions, areas, pins, onSelect, label }: {
    regions: { id: string; count: number; label: string }[]
    areas: { id: string; label: string }[]
    pins: { id: string; count: number; label: string }[]
    onSelect: (selection: { kind: 'region' | 'area' | 'pin'; id: string }) => void
    label: string
  }) => (
    <div role="region" aria-label={label}>
      {[...regions.map((item) => ({ ...item, kind: 'region' as const, text: `region ${item.id} ${item.count}` })),
        ...areas.map((item) => ({ ...item, kind: 'area' as const, text: `area ${item.id}` })),
        ...pins.map((item) => ({ ...item, kind: 'pin' as const, text: `pin ${item.id} ${item.count}` }))]
        .map((item) => (
          <button key={`${item.kind}:${item.id}`} type="button" title={item.label} onClick={() => { onSelect({ kind: item.kind, id: item.id }) }}>
            {item.text}
          </button>
        ))}
    </div>
  ),
}))

const me = { id: OFFICER_ID, email: 'officer@example.invalid', role: 'officer', country: 'LK' }
const country = {
  code: 'lk',
  name: 'Sri Lanka',
  map_region: { bounding_box: { south: 5.8, west: 79.5, north: 9.9, east: 82 }, default_centre: { lat: 7.87, lng: 80.77 }, default_zoom: 7 },
  districts: { colombo: { names: { en: 'Colombo' } } },
}

function mockBackend() {
  const fetchMock = vi.fn(async (url: string) => new Response(JSON.stringify(url.endsWith('/auth/me') ? me : country), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

beforeEach(() => { resetFakeAuth(); fakeAuth.session = fakeSession('officer') })
afterEach(() => { vi.unstubAllGlobals() })

const openCase = async (id: string) => within(await screen.findByRole('article', { name: `Case ${id}` }))

describe('case queue', () => {
  it('lists open cases, high priority and most serious first', async () => {
    mockBackend()
    renderApp('/console')
    const list = within(await screen.findByRole('region', { name: 'Cases' }))
    // Inside the console the header has no link back to it.
    expect(screen.queryByRole('link', { name: 'Console' })).not.toBeInTheDocument()
    const links = await list.findAllByRole('link')
    expect(links.map((link) => /SAMPLE-\d+/.exec(link.textContent ?? '')?.[0]))
      .toEqual(['SAMPLE-1042', 'SAMPLE-1047', 'SAMPLE-1051', 'SAMPLE-1055', 'SAMPLE-1039'])
    fireEvent.click(list.getByRole('button', { name: /^Closed/ }))
    expect(list.getAllByRole('link')).toHaveLength(1)
  })

  it('shows an anonymous case without any identity, and labels AI output as an estimate', async () => {
    mockBackend()
    renderApp('/console/cases/SAMPLE-1042')
    const detail = await openCase('SAMPLE-1042')
    expect(await detail.findByText(/AI estimate, not a verified fact/)).toBeInTheDocument()
    expect(detail.getByText(/Anonymous\. The reporter has not agreed/)).toBeInTheDocument()
    expect(detail.queryByText(/@/)).not.toBeInTheDocument()
    // A coarse area is described in words, never by its grid cell id.
    expect(await detail.findByText(/Western Province, within about 1 km/)).toBeInTheDocument()
    expect(detail.queryByText(/sample-cell|grid cell/i)).not.toBeInTheDocument()
    expect(detail.getByText('Sent to a person: higher severity')).toBeInTheDocument()
    expect(detail.getByText('A description of the person')).toBeInTheDocument()
  })

  it('shows warning signs, and a case whose analysis failed without a summary', async () => {
    mockBackend()
    const first = renderApp('/console/cases/SAMPLE-1047')
    const flagged = await openCase('SAMPLE-1047')
    expect(await flagged.findByText('Someone may be in danger now')).toBeInTheDocument()
    expect(flagged.getByText('High priority')).toBeInTheDocument()
    first.unmount()
    renderApp('/console/cases/SAMPLE-1055')
    const failed = await openCase('SAMPLE-1055')
    expect(await failed.findByText(/automatic analysis did not finish, so there is no summary/)).toBeInTheDocument()
    expect(failed.queryByText(/AI estimate, not a verified fact/)).not.toBeInTheDocument()
    // Officers never see report text, so the guide says how to judge the case without it.
    expect(failed.getByText(/Judge this case from its area, time and priority/)).toBeInTheDocument()
    expect(failed.getByText(/review it before you dismiss it/)).toBeInTheDocument()
    // Standard priority: no warning sign was found before the analysis stopped.
    expect(failed.queryByText(/Treat this case as urgently/)).not.toBeInTheDocument()
  })

  it('marks a failed analysis on the queue card', async () => {
    mockBackend()
    renderApp('/console')
    const list = within(await screen.findByRole('region', { name: 'Cases' }))
    const card = (await list.findAllByRole('link')).find((link) => link.textContent?.includes('SAMPLE-1055'))!
    expect(within(card).getByText('Analysis did not finish')).toBeInTheDocument()
    const finished = list.getAllByRole('link').filter((link) => !link.textContent?.includes('SAMPLE-1055'))
    finished.forEach((link) => { expect(within(link).queryByText('Analysis did not finish')).not.toBeInTheDocument() })
  })

  it('tells the officer to treat a high priority failed analysis as urgent', async () => {
    const failedCase = sampleCases.find((item) => item.id === 'SAMPLE-1055')!
    const original = failedCase.priority
    failedCase.priority = 'high'
    try {
      mockBackend()
      renderApp('/console/cases/SAMPLE-1055')
      const failed = await openCase('SAMPLE-1055')
      expect(await failed.findByText(/Treat this case as urgently as any other high priority case/)).toBeInTheDocument()
      expect(failed.getByText('High priority')).toBeInTheDocument()
    } finally {
      failedCase.priority = original
    }
  })

  it('shows account details only for a consented case, and never calls unknown severity low', async () => {
    mockBackend()
    const first = renderApp('/console/cases/SAMPLE-1047')
    expect(await (await openCase('SAMPLE-1047')).findByText('reporter@example.invalid')).toBeInTheDocument()
    first.unmount()
    renderApp('/console/cases/SAMPLE-1051')
    const detail = await openCase('SAMPLE-1051')
    expect((await detail.findAllByText('Severity unknown')).length).toBeGreaterThan(0)
    expect(detail.queryByText('Lower severity')).not.toBeInTheDocument()
  })
})

describe('whole country view', () => {
  it('starts with the officer area, and adds other regions read-only when asked', async () => {
    mockBackend()
    renderApp('/console')
    const list = within(await screen.findByRole('region', { name: 'Cases' }))
    await list.findAllByRole('link')
    expect(list.queryByText(/SAMPLE-1060/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'My area' })).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(screen.getByRole('button', { name: 'All of Sri Lanka' }))
    const outside = (await list.findByText('Case SAMPLE-1060')).closest('a') as HTMLElement
    expect(within(outside).getByText('Outside your area')).toBeInTheDocument()

    fireEvent.click(outside)
    const detail = await openCase('SAMPLE-1060')
    expect(await detail.findByText(/outside your area\. You can read it/)).toBeInTheDocument()
    expect(detail.queryByRole('button', { name: 'Review action' })).not.toBeInTheDocument()
    // The sample reporter shared their identity, but not with officers outside the area.
    expect(detail.queryByText(/@/)).not.toBeInTheDocument()
    expect(detail.getByText(/shown only to officers responsible for this area/)).toBeInTheDocument()
  })

  it('refuses a decision outside the area in the sample source too', async () => {
    const source = createMockSource('Fictional officer')
    const far = sampleCases.find((item) => item.id === 'SAMPLE-1060')!
    await expect(source.recordAction(far, { decision: 'confirm', reason: 'x', idempotencyKey: 'fictional-key-2' })).rejects.toMatchObject({ status: 403 })
    expect((await source.listActions()).items.every((item) => item.region !== 'northern')).toBe(true)
  })
})

describe('actions with reasons', () => {
  it('requires a decision and a non-blank reason', async () => {
    mockBackend()
    renderApp('/console/cases/SAMPLE-1042')
    const detail = await openCase('SAMPLE-1042')
    fireEvent.change(await detail.findByLabelText('Reason (required)'), { target: { value: '   ' } })
    fireEvent.click(detail.getByRole('button', { name: 'Review action' }))
    expect(detail.getByText('Choose a decision.')).toBeInTheDocument()
    expect(detail.getByText('Enter a reason.')).toBeInTheDocument()
    expect(detail.queryByRole('button', { name: 'Record action' })).not.toBeInTheDocument()
  })

  it('reviews, records, closes the case and adds the entry to the log with who, when and why', async () => {
    mockBackend()
    renderApp('/console/cases/SAMPLE-1042')
    const detail = await openCase('SAMPLE-1042')
    fireEvent.click(await detail.findByRole('radio', { name: 'Confirm' }))
    fireEvent.change(detail.getByLabelText('Reason (required)'), { target: { value: '  Fictional test reason.  ' } })
    fireEvent.click(detail.getByRole('button', { name: 'Review action' }))
    expect(detail.getByText('Check before recording: case SAMPLE-1042')).toBeInTheDocument()
    fireEvent.click(detail.getByRole('button', { name: 'Record action' }))

    expect(await detail.findByText(/Added to the sample action log\. Nothing was sent or saved\./)).toBeInTheDocument()
    expect(await detail.findByText('This case has a final decision. No further actions are offered.')).toBeInTheDocument()
    expect(detail.queryByRole('button', { name: 'Review action' })).not.toBeInTheDocument()
    // The confirmation survives the case closing and still has focus.
    expect(detail.getByRole('status')).toHaveFocus()
    expect(await detail.findByText('Fictional test reason.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('link', { name: 'Action log' }))
    const row = within((await screen.findByText('Fictional test reason.')).closest('tr') as HTMLElement)
    expect(row.getByText('officer@example.invalid')).toBeInTheDocument()
    expect(row.getByText('SAMPLE-1042')).toBeInTheDocument()
    expect(row.getByText('Confirm')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /edit|delete/i })).not.toBeInTheDocument()
  })

  it('keeps every request for more information in the case history', async () => {
    mockBackend()
    renderApp('/console/cases/SAMPLE-1031')
    const detail = await openCase('SAMPLE-1031')
    fireEvent.click(await detail.findByRole('radio', { name: 'Request more information' }))
    fireEvent.change(detail.getByLabelText('Reason (required)'), { target: { value: 'Second fictional request.' } })
    fireEvent.click(detail.getByRole('button', { name: 'Review action' }))
    fireEvent.click(detail.getByRole('button', { name: 'Record action' }))
    expect(await detail.findByText(/Added to the sample action log/)).toBeInTheDocument()
    expect(await detail.findByText('Second fictional request.')).toBeInTheDocument()
    // The earlier request from the sample log is still there.
    expect(detail.getByText(/the time of day is needed/)).toBeInTheDocument()
    expect(detail.getByRole('button', { name: 'Review action' })).toBeInTheDocument()
  })

  it('does not let the sample source add actions to a decided case', async () => {
    const source = createMockSource('Fictional officer')
    const closed = sampleCases.find((item) => item.status === 'confirmed')!
    await expect(source.recordAction(closed, { decision: 'dismiss', reason: 'x', idempotencyKey: 'fictional-key' })).rejects.toMatchObject({ status: 409 })
  })
})

describe('hotspot map', () => {
  const mapName = 'Map of reported-activity areas in Sri Lanka'
  const markers = async (count: number) => {
    const map = within(await screen.findByRole('region', { name: mapName }))
    await vi.waitFor(() => { expect(map.getAllByRole('button')).toHaveLength(count) })
    return map.getAllByRole('button').map((button) => button.textContent)
  }
  const panel = (name: string) => screen.findByRole('region', { name })

  it('starts with every province of the country and its number of cases, and a province shows where its cases are', async () => {
    mockBackend()
    renderApp('/console/map')
    // Eastern has only a district-only case and this test country has no district centres, so it is listed, not drawn.
    expect(await markers(4)).toEqual(['region western 4', 'region southern 2', 'region central 1', 'region northern 1'])
    expect(screen.getByRole('button', { name: 'All of Sri Lanka' })).toHaveAttribute('aria-pressed', 'true')
    const provinces = within(await panel('Provinces'))
    expect(provinces.getByRole('button', { name: /Western Province/ })).toHaveTextContent('4 cases')
    expect(within(provinces.getByRole('button', { name: /Eastern Province/ })).getByText('Outside your area')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'My area' }))
    expect(await markers(3)).toEqual(['region western 4', 'region southern 2', 'region central 1'])
    fireEvent.click(screen.getByRole('button', { name: 'All of Sri Lanka' }))
    await markers(4)

    fireEvent.click(screen.getByRole('button', { name: 'region western 4' }))
    const western = within(await panel('Western Province'))
    expect(western.getByRole('heading', { name: 'Western Province' })).toHaveFocus()
    expect(western.getByText('4 cases')).toBeInTheDocument()
    // The open province's report areas (shaded, no number) and its cases as pins; the other provinces stay as totals.
    expect(await markers(7)).toEqual(['region southern 2', 'region central 1', 'region northern 1', 'area western/hotspot-1', 'area western/hotspot-2',
      'pin sample-cell-colombo-01 1', 'pin sample-cell-colombo-02 1'])
    // Every case of the province is listed, district-only ones too, described without grid cell ids.
    expect(western.getAllByRole('button', { name: /^Case SAMPLE-/ })).toHaveLength(4)
    expect(western.queryByText(/sample-cell|grid cell/i)).not.toBeInTheDocument()
  })

  it('opens a pin, then a case beside the map with its decision form in the officer area', async () => {
    mockBackend()
    renderApp('/console/map?region=western')
    fireEvent.click(await screen.findByRole('button', { name: 'pin sample-cell-colombo-02 1' }))
    const pin = within(await panel('1 case'))
    expect(pin.getByText('Western Province, within about 1 km')).toBeInTheDocument()
    fireEvent.click(pin.getByRole('button', { name: /Case SAMPLE-1031/ }))

    const detail = await openCase('SAMPLE-1031')
    expect(await detail.findByRole('button', { name: 'Review action' })).toBeInTheDocument()
    expect(detail.queryByRole('link', { name: /Back to the queue/ })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back to the list' }))
    expect(await panel('1 case')).toBeInTheDocument()
  })

  it('opens cases outside the officer area read-only', async () => {
    mockBackend()
    renderApp('/console/map')
    fireEvent.click(await screen.findByRole('button', { name: 'region northern 1' }))
    fireEvent.click(await screen.findByRole('button', { name: 'pin sample-cell-jaffna-01 1' }))
    const pin = within(await panel('1 case'))
    const row = pin.getByRole('button', { name: /Case SAMPLE-1060/ })
    expect(within(row).getByText('Outside your area')).toBeInTheDocument()
    fireEvent.click(row)
    const detail = await openCase('SAMPLE-1060')
    expect(await detail.findByText(/outside your area\. You can read it/)).toBeInTheDocument()
    expect(detail.queryByRole('button', { name: 'Review action' })).not.toBeInTheDocument()
  })

  it('shows what was reported in an area and the cases inside it', async () => {
    mockBackend()
    renderApp('/console/map?region=western')
    fireEvent.click(await screen.findByRole('button', { name: 'area western/hotspot-1' }))
    const area = within(await panel('Reported area'))
    expect(area.getByText('Western Province · 14 reports in the last 30 days')).toBeInTheDocument()
    expect(area.getByText('Verbal sexual harassment')).toBeInTheDocument()
    expect(area.getByText('Cases here (1)')).toBeInTheDocument()
    expect(area.getByRole('button', { name: /Case SAMPLE-1042/ })).toBeInTheDocument()
  })

  it('opens a case on the map from the case itself', async () => {
    mockBackend()
    renderApp('/console/cases/SAMPLE-1031')
    fireEvent.click(await (await openCase('SAMPLE-1031')).findByRole('link', { name: 'Show on map' }))
    expect(await screen.findByRole('button', { name: 'Back to the list' })).toBeInTheDocument()
    const trail = within(screen.getByRole('navigation', { name: 'Map level' }))
    expect(trail.getByRole('button', { name: 'Western Province' })).toBeInTheDocument()
    expect(trail.getByText('Case SAMPLE-1031')).toBeInTheDocument()
  })

  it('labels the incident types the hotspots module reports, once each', () => {
    const area = { ...sampleAreas[0], incidentCategories: ['verbal_harassment', 'stalking', 'made_up', 'also_made_up'], safetyConcerns: [] }
    expect(areaIssues(area).map((issue) => issue.labelKey))
      .toEqual(['issues.incident.verbal_harassment', 'issues.incident.stalking', 'issues.incident.UNKNOWN'])
  })

  it('ignores an address naming something that does not exist', async () => {
    mockBackend()
    renderApp('/console/map?region=made-up&pin=made-up&case=made-up')
    expect(await panel('Provinces')).toBeInTheDocument()
  })

  it('has sample areas shaped like published ones', () => {
    for (const area of sampleAreas) {
      expect(area.reportCount).toBeGreaterThanOrEqual(MIN_HOTSPOT_REPORTS)
      expect(area.radiusM).toBeGreaterThanOrEqual(500)
      expect(area.id.startsWith(`${area.region}/`)).toBe(true)
    }
  })

  it('reads the map region from the backend country record without sending a token', async () => {
    const fetchMock = mockBackend()
    renderApp('/console/map')
    await screen.findByRole('region', { name: /Sri Lanka/ })
    const call = fetchMock.mock.calls.find(([url]) => url.endsWith('/config/country/lk')) as unknown as [string, RequestInit]
    expect(call[1].headers).not.toHaveProperty('Authorization')
  })
})
