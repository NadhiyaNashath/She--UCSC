import { screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { ApiRequestError } from '../services/api/client'
import { OFFICER_ID, fakeAuth, fakeSession, resetFakeAuth } from './fakeSupabase'
import { renderApp } from './renderApp'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))
// A data source whose requests are refused because the token is no longer valid.
vi.mock('../services/authority', () => {
  const refuse = async () => { throw new ApiRequestError(401) }
  return {
    createAuthoritySource: () => ({
      mode: 'api', sendsDecision: false, listCases: refuse, getCase: refuse, recordAction: refuse,
      getHotspots: refuse, getCellDetail: refuse, listActions: refuse,
    }),
  }
})

const me = { id: OFFICER_ID, email: 'officer@example.invalid', role: 'officer', country: 'LK' }

beforeEach(() => { resetFakeAuth(); fakeAuth.session = fakeSession('officer') })
afterEach(() => { vi.unstubAllGlobals() })

it('signs out and explains on the login page when the backend refuses the session', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(url.endsWith('/auth/me') ? me : {}), { status: 200 })))
  renderApp('/console')
  expect(await screen.findByText('Your session has ended. Please log in again.')).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Officer log in' })).toBeInTheDocument()
  expect(fakeAuth.signOut).toHaveBeenCalledWith({ scope: 'local' })
})
