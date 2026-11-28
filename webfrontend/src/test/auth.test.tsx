import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { OFFICER_ID, fakeAuth, fakeSession, mockMe, resetFakeAuth } from './fakeSupabase'
import { renderApp } from './renderApp'

vi.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: () => ({ auth: fakeAuth }) }))

const me = { id: OFFICER_ID, email: 'officer@example.invalid', role: 'officer', country: 'LK' }

beforeEach(resetFakeAuth)
afterEach(() => { vi.unstubAllGlobals() })

async function submitLogin() {
  fireEvent.change(await screen.findByLabelText('Email'), { target: { value: 'officer@example.invalid' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'Fictional123' } })
  fireEvent.click(screen.getByRole('button', { name: 'Log in' }))
}

describe('officer authentication', () => {
  it('sends a signed-out visitor from the console to the login page', async () => {
    mockMe(200, me)
    renderApp('/console')
    expect(await screen.findByRole('heading', { name: 'Officer log in' })).toBeInTheDocument()
    expect(screen.queryByText(/sign up/i)).not.toBeInTheDocument()
  })

  it('logs an officer in with Supabase, confirms with GET /auth/me and opens the console', async () => {
    const fetchMock = mockMe(200, me)
    fakeAuth.signInWithPassword.mockImplementation(async () => {
      fakeAuth.session = fakeSession('officer')
      return { data: { session: fakeAuth.session }, error: null }
    })
    renderApp('/login')
    await submitLogin()

    expect(await screen.findByRole('heading', { name: 'Authority console' })).toBeInTheDocument()
    expect(fakeAuth.signInWithPassword).toHaveBeenCalledWith({ email: 'officer@example.invalid', password: 'Fictional123' })
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('http://api.test/auth/me')
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer fictional.access.token')
    expect(screen.getByRole('button', { name: 'Log out' })).toBeInTheDocument()
  })

  it('rejects a traveller account and signs it out without calling the backend', async () => {
    const fetchMock = mockMe(200, { ...me, role: 'traveller' })
    fakeAuth.signInWithPassword.mockImplementation(async () => {
      fakeAuth.session = fakeSession('traveller')
      return { data: { session: fakeAuth.session }, error: null }
    })
    renderApp('/login')
    await submitLogin()

    expect(await screen.findByRole('alert')).toHaveTextContent(/not an officer account/i)
    expect(fakeAuth.signOut).toHaveBeenCalledWith({ scope: 'local' })
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('shows one message for any wrong email or password', async () => {
    mockMe(200, me)
    fakeAuth.signInWithPassword.mockResolvedValue({ data: { session: null }, error: { status: 400, code: 'invalid_credentials' } })
    renderApp('/login')
    await submitLogin()
    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password.')
  })

  it('signs out an officer token that has no backend profile', async () => {
    mockMe(404, { detail: 'Profile not found' })
    fakeAuth.signInWithPassword.mockImplementation(async () => {
      fakeAuth.session = fakeSession('officer')
      return { data: { session: fakeAuth.session }, error: null }
    })
    renderApp('/login')
    await submitLogin()
    expect(await screen.findByRole('alert')).toHaveTextContent(/not set up yet/i)
    expect(fakeAuth.signOut).toHaveBeenCalled()
  })

  it('restores an officer session and logs out locally', async () => {
    mockMe(200, me)
    fakeAuth.session = fakeSession('officer')
    renderApp('/console')
    expect(await screen.findByRole('heading', { name: 'Authority console' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Log out' }))
    await waitFor(() => { expect(fakeAuth.signOut).toHaveBeenCalledWith({ scope: 'local' }) })
    expect(await screen.findByRole('link', { name: /log in/i })).toBeInTheDocument()
  })
})
