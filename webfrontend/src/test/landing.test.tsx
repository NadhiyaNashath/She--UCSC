import { screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fakeAuth, resetFakeAuth } from './fakeSupabase'
import { renderApp } from './renderApp'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))

beforeEach(resetFakeAuth)

describe('landing page', () => {
  it('has exactly one log in link, in the header', async () => {
    const { container } = renderApp('/')
    expect(screen.getAllByRole('heading', { level: 1 }).length).toBeGreaterThan(0)
    expect(await screen.findAllByRole('link', { name: /log in/i })).toHaveLength(1)
    const hrefs = [...container.querySelectorAll('a')].map((a) => a.getAttribute('href'))
    expect(hrefs.every((href) => href === '/' || href === '/login' || href === '#main')).toBe(true)
  })

  it('shows the not-found page for unknown routes', () => {
    renderApp('/report')
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.queryByText(/report an incident/i)).not.toBeInTheDocument()
  })
})
