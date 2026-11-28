import { fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { sampleAreas, sampleCases } from '../services/authority/fixtures'
import { MIN_HOTSPOT_REPORTS } from '../services/authority/types'
import { createMockSource } from '../services/authority/mockSource'
import { OFFICER_ID, fakeAuth, fakeSession, resetFakeAuth } from './fakeSupabase'
import { renderApp } from './renderApp'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))
// Leaflet needs a real layout engine; the map is checked in a browser. This stub records what it was given.
vi.mock('../features/authority/components/HotspotMapCanvas', () => ({
  default: ({ markers, onSelect, label }: {
    markers: { kind: 'region' | 'area'; id: string; count: number; selected?: boolean }[]
    onSelect: (marker: { kind: 'region' | 'area'; id: string }) => void
    label: string
  }) => (
    <div role="region" aria-label={label}>
      {markers.map((marker) => (
        <button key={marker.id} type="button" data-selected={Boolean(marker.selected)} onClick={() => { onSelect(marker) }}>
          {`${marker.kind} ${marker.id} ${marker.count}`}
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
    expect(await detail.findByText(/Colombo · grid cell/)).toBeInTheDocument()
    expect(detail.getByText(/The severity estimate is high/)).toBeInTheDocument()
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
  })

  it('shows account details only for a consented case, and never calls unknown severity low', async () => {
    mockBackend()
    const first = renderApp('/console/cases/SAMPLE-1047')
    expect(await (await openCase('SAMPLE-1047')).findByText('reporter@example.invalid')).toBeInTheDocument()
    first.unmount()
    renderApp('/console/cases/SAMPLE-1051')
    const detail = await openCase('SAMPLE-1051')
    expect(await detail.findByText(/Unknown does not mean low/)).toBeInTheDocument()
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

  it('goes from province counts to areas to what was reported, and opens a case from the province', async () => {
    mockBackend()
    renderApp('/console/map')
    const map = within(await screen.findByRole('region', { name: mapName }))
    expect(screen.getByText(/not a measure of how dangerous a place is/)).toBeInTheDocument()
    expect(map.getAllByRole('button').map((button) => button.textContent))
      .toEqual(['region western 21', 'region central 6', 'region southern 4'])

    fireEvent.click(map.getByRole('button', { name: 'region western 21' }))
    const region = within(await screen.findByRole('region', { name: 'Western Province' }))
    expect(region.getByText(/21 reports · 2 areas · 4 cases/)).toBeInTheDocument()
    // Two report areas, and a pin for each grid cell with cases (district-only cases have no point).
    expect(map.getAllByRole('button').map((button) => button.textContent)).toEqual([
      'area western/hotspot-1 14', 'area western/hotspot-2 7',
      'case sample-cell-colombo-01 1', 'case sample-cell-colombo-02 1'])
    expect(await region.findByText('Escalated cases (4)')).toBeInTheDocument()
    expect(region.queryByText(/@/)).not.toBeInTheDocument()

    fireEvent.click(map.getByRole('button', { name: 'area western/hotspot-1 14' }))
    const title = 'Western Province · Area 1'
    const area = within(await screen.findByRole('region', { name: title }))
    expect(area.getByRole('heading', { name: title })).toHaveFocus()
    expect(area.getByText('14 reports in the last 30 days')).toBeInTheDocument()
    // The mobile app's labels for the hotspot vocabulary.
    expect(area.getByText('Verbal sexual harassment')).toBeInTheDocument()
    expect(area.getByText('Bus stop felt unsafe')).toBeInTheDocument()
    expect(area.getByText(/same areas travellers see/)).toBeInTheDocument()
    // The case whose grid cell lies inside the area, and only that one.
    expect(await area.findByText('Cases inside this area (1)')).toBeInTheDocument()
    expect(area.getByRole('link', { name: 'Open case SAMPLE-1042' })).toBeInTheDocument()

    fireEvent.click(within(screen.getByRole('navigation', { name: 'Map level' })).getByRole('button', { name: 'Western Province' }))
    const back = within(await screen.findByRole('region', { name: 'Western Province' }))
    fireEvent.click(await back.findByRole('link', { name: 'Open case SAMPLE-1042' }))
    const detail = await openCase('SAMPLE-1042')
    fireEvent.click(detail.getByRole('link', { name: 'Back to the hotspot map' }))
    expect(await screen.findByRole('region', { name: 'Western Province' })).toBeInTheDocument()

    fireEvent.click(within(screen.getByRole('navigation', { name: 'Map level' })).getByRole('button', { name: 'Sri Lanka' }))
    expect(await screen.findByRole('region', { name: 'Provinces' })).toBeInTheDocument()
  })

  it('pins each case at its grid cell, and a pin opens the cases there', async () => {
    mockBackend()
    renderApp('/console/map?region=western')
    const pin = await screen.findByRole('button', { name: 'case sample-cell-colombo-02 1' })
    fireEvent.click(pin)
    const title = 'Grid cell sample-cell-colombo-02'
    const cell = within(await screen.findByRole('region', { name: title }))
    expect(cell.getByRole('heading', { name: title })).toHaveFocus()
    expect(cell.getByText(/never shows where a report was made/)).toBeInTheDocument()
    expect(await cell.findByText('Cases in this grid cell (1)')).toBeInTheDocument()
    expect(cell.getByText(/bag being snatched/)).toBeInTheDocument()
    fireEvent.click(cell.getByRole('link', { name: 'Open case SAMPLE-1031' }))
    const detail = await openCase('SAMPLE-1031')
    fireEvent.click(detail.getByRole('link', { name: 'Back to the hotspot map' }))
    expect(await screen.findByRole('region', { name: title })).toBeInTheDocument()
  })

  it('shows the whole country read-only, and says when an area has no incident types recorded', async () => {
    mockBackend()
    renderApp('/console/map')
    await screen.findByRole('region', { name: mapName })
    fireEvent.click(screen.getByRole('button', { name: 'All of Sri Lanka' }))
    expect(await screen.findByText(/Showing every region, read-only/)).toBeInTheDocument()
    // The map reloads for the wider view, so look it up again.
    fireEvent.click(await screen.findByRole('button', { name: 'region northern 3' }))
    fireEvent.click(await screen.findByRole('button', { name: 'area northern/hotspot-1 3' }))
    const area = within(await screen.findByRole('region', { name: 'Northern Province · Area 1' }))
    expect(area.getByText('Outside your area: view only.')).toBeInTheDocument()
    expect(area.getByText(/not yet recorded for map areas/)).toBeInTheDocument()
  })

  it('opens district-only cases from their total and offers nothing below the minimum', async () => {
    mockBackend()
    renderApp('/console/map')
    const totals = within(await screen.findByRole('region', { name: 'District totals (not mapped)' }))
    expect(totals.getByText('Kurunegala').nextSibling).toHaveTextContent('Not enough data')
    expect(totals.queryByRole('button', { name: /Kurunegala/ })).not.toBeInTheDocument()

    fireEvent.click(totals.getByRole('button', { name: /Gampaha/ }))
    const district = within(await screen.findByRole('region', { name: 'Gampaha' }))
    expect(district.getByText('9 reports gave only this district. They are not on the map.')).toBeInTheDocument()
    expect(await district.findByRole('link', { name: 'Open case SAMPLE-1039' })).toBeInTheDocument()
  })

  it('ignores an address naming an area that is not published', async () => {
    mockBackend()
    renderApp('/console/map?district=kurunegala&area=made-up')
    expect(await screen.findByRole('region', { name: 'Provinces' })).toBeInTheDocument()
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
