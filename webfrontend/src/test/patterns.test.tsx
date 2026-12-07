import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { I18nextProvider } from 'react-i18next'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { PatternsPage } from '../features/authority/pages/PatternsPage'
import i18n from '../i18n'
import { ApiRequestError } from '../services/api/client'
import { actPattern, getPattern, listPatterns, type PatternDetail } from '../services/authority/patterns'

vi.mock('../services/authority/patterns', () => ({ listPatterns: vi.fn(), getPattern: vi.fn(), actPattern: vi.fn() }))
vi.mock('../features/authority/hooks/useSessionGuard', () => ({ useSessionGuard: () => () => false }))

const id = '00000000-0000-4000-8000-000000000001'
const detail: PatternDetail = {
  id, reference_code: 'RP-FICTIONAL', country: 'lk', region: 'western', grid_id: 'grid-A',
  incident_type: 'verbal_harassment', event_count: 3, report_count: 4, date_count: 3,
  first_date: '2026-12-01', last_date: '2026-12-05', status: 'awaiting_review', priority: 'standard',
  qualifies: true, signature: 'a'.repeat(64), updated_at: '2026-12-05T10:00:00Z',
  reports: [{ report_id: id, reference_code: 'SS-FICTIONAL', incident_date: '2026-12-01', time_period: 'night',
    severity: 'medium', summary: 'A fictional processed summary.', case_id: null, eligible: true, event_key: 'day:night', excluded: false }],
  actions: [], reports_next_cursor: null,
}
function open() {
  render(<I18nextProvider i18n={i18n}><MemoryRouter initialEntries={[`/console/patterns/${id}`]}>
    <Routes><Route path="/console/patterns/:patternId" element={<PatternsPage />} /></Routes>
  </MemoryRouter></I18nextProvider>)
}
beforeEach(async () => {
  vi.resetAllMocks()
  await i18n.changeLanguage('en')
  vi.mocked(listPatterns).mockResolvedValue({ items: [detail], next_cursor: null })
  vi.mocked(getPattern).mockResolvedValue(detail)
  vi.mocked(actPattern).mockResolvedValue(detail)
})

describe('recurring incident review', () => {
  it('shows one grouped case, event counts and processed report timeline', async () => {
    open()
    expect(await screen.findByText('A fictional processed summary.')).toBeInTheDocument()
    expect(screen.getByText('SS-FICTIONAL')).toBeInTheDocument()
    expect(screen.getAllByText('3 candidate events · 4 eligible reports · 3 incident dates')).toHaveLength(2)
    expect(screen.getByText(/Reports on the same date/)).toBeInTheDocument()
  })
  it('records an explicitly reasoned confirmation with the current signature and a replay key', async () => {
    open()
    await screen.findByText('SS-FICTIONAL')
    fireEvent.change(screen.getByLabelText('Reason for this action'), { target: { value: 'Reviewed the linked incidents.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Record review action' }))
    await waitFor(() => expect(actPattern).toHaveBeenCalledOnce())
    expect(vi.mocked(actPattern).mock.calls[0][1]).toEqual({ action: 'confirm', reason: 'Reviewed the linked incidents.', signature: detail.signature })
    expect(vi.mocked(actPattern).mock.calls[0][2]).toMatch(/^[0-9a-f-]{36}$/)
  })
  it('reuses the key after an uncertain result rather than submitting a second action', async () => {
    vi.mocked(actPattern).mockRejectedValueOnce(new ApiRequestError(0))
    open(); await screen.findByText('SS-FICTIONAL')
    fireEvent.change(screen.getByLabelText('Reason for this action'), { target: { value: 'Reviewed.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Record review action' }))
    await screen.findByRole('alert')
    fireEvent.click(screen.getByRole('button', { name: 'Record review action' }))
    await waitFor(() => expect(actPattern).toHaveBeenCalledTimes(2))
    expect(vi.mocked(actPattern).mock.calls[0][2]).toEqual(vi.mocked(actPattern).mock.calls[1][2])
  })
  it('does not allow confirmation below the threshold', async () => {
    vi.mocked(getPattern).mockResolvedValue({ ...detail, qualifies: false })
    open(); await screen.findByText('SS-FICTIONAL')
    fireEvent.change(screen.getByLabelText('Reason for this action'), { target: { value: 'Reviewed.' } })
    expect(screen.getByRole('button', { name: 'Record review action' })).toBeDisabled()
  })
})
