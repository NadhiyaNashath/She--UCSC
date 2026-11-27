import { fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { sampleCases, sampleCellDetails, sampleCells } from '../services/authority/fixtures'
import { createMockSource } from '../services/authority/mockSource'
import { OFFICER_ID, fakeAuth, fakeSession, resetFakeAuth } from './fakeSupabase'
import { renderApp } from './renderApp'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))
// Leaflet needs a real layout engine; the map is checked in a browser. This stub records what it was given.
vi.mock('../features/authority/components/HotspotMapCanvas', () => ({
  default: ({ markers, onSelect, label }: {
    markers: { kind: 'district' | 'cell'; id: string; count: number; selected?: boolean }[]
    onSelect: (marker: { kind: 'district' | 'cell'; id: string }) => void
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
  it('lists open cases, most serious first', async () => {
    mockBackend()
    renderApp('/console')
    const list = within(await screen.findByRole('region', { name: 'Cases' }))
    // Inside the console the header has no link back to it.
    expect(screen.queryByRole('link', { name: 'Console' })).not.toBeInTheDocument()
    const links = await list.findAllByRole('link')
    expect(links.map((link) => /SAMPLE-\d+/.exec(link.textContent ?? '')?.[0]))
      .toEqual(['SAMPLE-1042', 'SAMPLE-1047', 'SAMPLE-1051', 'SAMPLE-1039'])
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
    await expect(source.recordAction(closed, { decision: 'dismiss', reason: 'x' })).rejects.toMatchObject({ status: 409 })
  })
})

describe('hotspot map', () => {
  const mapName = 'Map of reported-activity grid cells in Sri Lanka'

  it('goes from district counts to cells to what was reported, then opens a case and comes back', async () => {
    mockBackend()
    renderApp('/console/map')
    const map = within(await screen.findByRole('region', { name: mapName }))
    expect(screen.getByText(/not how dangerous a place is/)).toBeInTheDocument()
    expect(map.getAllByRole('button').map((button) => button.textContent))
      .toEqual(['district colombo 21', 'district kandy 6', 'district galle 4', 'district jaffna 3'])

    fireEvent.click(map.getByRole('button', { name: 'district colombo 21' }))
    const district = within(await screen.findByRole('region', { name: 'Colombo' }))
    expect(district.getByText(/21 reports · 2 mapped cells/)).toBeInTheDocument()
    expect(map.getAllByRole('button')).toHaveLength(2)

    fireEvent.click(map.getByRole('button', { name: 'cell sample-cell-colombo-01 14' }))
    const title = 'Colombo · grid cell sample-cell-colombo-01'
    const cell = within(await screen.findByRole('region', { name: title }))
    expect(cell.getByRole('heading', { name: title })).toHaveFocus()
    expect((await cell.findByText('Verbal harassment')).nextSibling).toHaveTextContent('6')
    expect(cell.getByText('Counts based on AI estimates')).toBeInTheDocument()
    expect(await cell.findByText('Escalated cases (1)')).toBeInTheDocument()
    expect(cell.getByText(/unwanted physical contact/)).toBeInTheDocument()
    expect(cell.queryByText(/@/)).not.toBeInTheDocument()

    fireEvent.click(cell.getByRole('link', { name: 'Open case SAMPLE-1042' }))
    const detail = await openCase('SAMPLE-1042')
    fireEvent.click(detail.getByRole('link', { name: 'Back to the hotspot map' }))
    expect(await screen.findByRole('region', { name: title })).toBeInTheDocument()

    fireEvent.click(within(screen.getByRole('navigation', { name: 'Map level' })).getByRole('button', { name: 'Sri Lanka' }))
    expect(await screen.findByRole('region', { name: 'Areas' })).toBeInTheDocument()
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
    renderApp('/console/map?district=kurunegala&cell=made-up')
    expect(await screen.findByRole('region', { name: 'Areas' })).toBeInTheDocument()
  })

  it('has sample breakdowns that add up and cover the sample cases in each cell', () => {
    for (const cell of sampleCells) {
      const { incidentTypes, periods } = sampleCellDetails[cell.cellId]
      for (const tallies of [incidentTypes, periods]) {
        expect(tallies.reduce((sum, item) => sum + item.count, 0)).toBe(cell.reportCount)
      }
      for (const item of sampleCases) {
        if (item.area?.kind !== 'coarse_point' || item.area.gridId !== cell.cellId) continue
        expect(incidentTypes.map((tally) => tally.key)).toContain(item.incidentType)
        expect(periods.map((tally) => tally.key)).toContain(item.period)
      }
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
