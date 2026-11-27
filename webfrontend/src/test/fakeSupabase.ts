import { vi } from 'vitest'

// A fictional Supabase auth client. No network, no real project, no real officer details.
export const OFFICER_ID = '00000000-0000-4000-8000-000000000001'

export function fakeSession(role: string) {
  return {
    access_token: 'fictional.access.token',
    refresh_token: 'fictional-refresh',
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    user: { id: OFFICER_ID, email: 'officer@example.invalid', app_metadata: { role }, user_metadata: {} },
  }
}

export const fakeAuth = {
  session: null as ReturnType<typeof fakeSession> | null,
  getSession: vi.fn(async () => ({ data: { session: fakeAuth.session }, error: null })),
  signInWithPassword: vi.fn(),
  signOut: vi.fn(async () => { fakeAuth.session = null; return { error: null } }),
  onAuthStateChange: vi.fn(() => ({ data: { subscription: { unsubscribe: vi.fn() } } })),
}

export function resetFakeAuth() {
  fakeAuth.session = null
  fakeAuth.getSession.mockClear()
  fakeAuth.signInWithPassword.mockReset()
  fakeAuth.signOut.mockClear()
  fakeAuth.onAuthStateChange.mockClear()
}

export function mockMe(status: number, body?: unknown) {
  const fetchMock = vi.fn(async () => new Response(body === undefined ? null : JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
