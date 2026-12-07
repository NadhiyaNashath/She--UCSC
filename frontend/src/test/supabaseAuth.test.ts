import { AppState, type AppStateStatus } from 'react-native';
import { z } from 'zod';

import { env } from '../config/env';
import { createApiClient } from '../services/api/client';
import { authenticatedRequest, getSupabaseAccessToken } from '../services/auth/accessToken';
import { getSupabaseClient } from '../services/auth/supabaseClient';
import { loginSchema, mapUser, supabaseAuth } from '../services/auth/supabaseAuth';
import { registrationSchema } from '../services/contracts/account';
import { loginErrorKey, signupErrorKey } from '../services/auth/errors';
import type { User as SupabaseUser } from '@supabase/supabase-js';
import { selectServices } from '../services';
import { testServices } from './fakes/services';

jest.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: jest.fn() }));

const user = { id: 'test-user', email: 'user@example.invalid', user_metadata: { display_name: 'Example User' }, app_metadata: { role: 'traveller' } };
const session = { user, access_token: 'test-access-token', refresh_token: 'test-refresh-token', expires_at: Math.floor(Date.now() / 1000) + 3600 };
const registration = { name: ' Example User ', email: 'user@example.invalid', password: ' Fictional123 ',
  confirmPassword: ' Fictional123 ', nic: '955501234V' };
const signupReply = { id: 'fictional-user-id', email: registration.email };
const auth = {
  getSession: jest.fn(), signInWithPassword: jest.fn(), setSession: jest.fn(), signOut: jest.fn(),
  startAutoRefresh: jest.fn(), stopAutoRefresh: jest.fn(), onAuthStateChange: jest.fn(),
  verifyOtp: jest.fn(), resend: jest.fn(),
};
function reply(body: unknown, status = 200) {
  return { ok: status < 400, status, text: async () => JSON.stringify(body) } as Response;
}

describe('backend signup and direct Supabase login', () => {
  const original = { ...env };
  beforeEach(() => {
env.apiBaseUrl = 'https://example.invalid';
    Object.values(auth).forEach((mock) => mock.mockReset());
    jest.mocked(getSupabaseClient).mockReset().mockReturnValue({ auth } as unknown as ReturnType<typeof getSupabaseClient>);
    auth.getSession.mockResolvedValue({ data: { session }, error: null });
    auth.signInWithPassword.mockResolvedValue({ data: { session }, error: null });
    auth.signOut.mockResolvedValue({ error: null });
    auth.startAutoRefresh.mockResolvedValue(undefined); auth.stopAutoRefresh.mockResolvedValue(undefined);
  });
  afterEach(() => { Object.assign(env, original); jest.restoreAllMocks(); });

  it('sends only the new snake_case signup payload, parses 201, and establishes no session', async () => {
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue(reply(signupReply, 201));
    expect(await supabaseAuth.signUp(registration)).toBeNull();
    expect(fetch.mock.calls[0][0]).toBe('https://example.invalid/auth/signup');
    expect(JSON.parse(fetch.mock.calls[0][1]?.body as string)).toEqual({
      name: 'Example User', email: registration.email, password: registration.password,
      confirm_password: registration.confirmPassword, nic: registration.nic,
    });
    expect(fetch.mock.calls[0][1]).toMatchObject({ method: 'POST', credentials: 'omit', cache: 'no-store', redirect: 'error' });
    expect((fetch.mock.calls[0][1]?.headers as Headers).has('Authorization')).toBe(false);
    expect(auth.setSession).not.toHaveBeenCalled();
  });

  it('validates NIC format only, normalizes spaces/case, and preserves password whitespace', () => {
    expect(registrationSchema.parse(registration).password).toBe(registration.password);
    expect(registrationSchema.parse({ ...registration, nic: ' 95 5501234v ' }).nic).toBe('955501234V');
    expect(registrationSchema.parse({ ...registration, nic: '199555001234' }).nic).toBe('199555001234');
    for (const patch of [{ nic: 'invalid' }, { name: 'A'.repeat(61) }, { password: 'short' },
      { password: 'abcdefgh', confirmPassword: 'abcdefgh' }, { password: '12345678', confirmPassword: '12345678' },
      { password: 'A1' + 'a'.repeat(71), confirmPassword: 'A1' + 'a'.repeat(71) }, { confirmPassword: 'Another123' }]) {
      expect(registrationSchema.safeParse({ ...registration, ...patch }).success).toBe(false);
    }
    expect(registrationSchema.safeParse({ ...registration, password: 'A1' + 'a'.repeat(70), confirmPassword: 'A1' + 'a'.repeat(70) }).success).toBe(true);
    expect(registrationSchema.safeParse({ ...registration, password: 'Abcdefg1', confirmPassword: 'Abcdefg1' }).success).toBe(true);
    expect(loginSchema.parse({ email: ' user@example.invalid ', password: ' p ' })).toEqual({ email: 'user@example.invalid', password: ' p ' });
  });

  it.each([undefined, '', '   '])('omits an absent or empty optional name (%j)', async (name) => {
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue(reply(signupReply, 201));
    await supabaseAuth.signUp({ ...registration, name });
    expect(JSON.parse(fetch.mock.calls[0][1]?.body as string)).toEqual({
      email: registration.email, password: registration.password, confirm_password: registration.confirmPassword, nic: registration.nic,
    });
  });

  it('strips unrelated input fields and normalizes NIC in the only outgoing request', async () => {
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue(reply(signupReply, 201));
    const input = { ...registration, nic: ' 95 5501234v ', phone_number: 'unused', role: 'admin',
      user_metadata: { role: 'admin' } };
    await supabaseAuth.signUp(input);
    const body = JSON.parse(fetch.mock.calls[0][1]?.body as string);
    expect(Object.keys(body).sort()).toEqual(['name', 'email', 'password', 'confirm_password', 'nic'].sort());
    expect(body.nic).toBe('955501234V');
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(getSupabaseClient).not.toHaveBeenCalled();
  });

  it.each([{}, { id: 'fictional' }, { id: null, email: registration.email }, undefined])(
    'rejects a malformed signup response (%j)', async (body) => {
      jest.spyOn(global, 'fetch').mockResolvedValue(reply(body, body === undefined ? 204 : 201));
      await expect(supabaseAuth.signUp(registration)).rejects.toMatchObject({ kind: 'invalid-response', message: 'auth.errors.generic' });
    },
  );

  it.each([[422, 'validation', 'auth.errors.eligibility'], [409, 'conflict', 'auth.errors.conflict'], [429, 'rate-limit', 'auth.errors.rateLimit']])(
    'maps signup HTTP %i to a fixed translation key without retaining server input', async (status, kind, key) => {
      const logs = [jest.spyOn(console, 'log').mockImplementation(() => undefined),
        jest.spyOn(console, 'warn').mockImplementation(() => undefined), jest.spyOn(console, 'error').mockImplementation(() => undefined)];
      jest.spyOn(global, 'fetch').mockResolvedValue(reply({ detail: `${registration.nic} ${registration.password}` }, status as number));
      let error: unknown;
      try { await supabaseAuth.signUp(registration); } catch (caught) { error = caught; }
      expect(error).toMatchObject({ status, kind, message: key });
      expect(signupErrorKey(error)).toBe(key);
      expect(error).not.toHaveProperty('cause');
      const exposed = JSON.stringify(error) + String(error) + (error as Error).stack;
      expect(exposed).not.toContain(registration.nic);
      expect(exposed).not.toContain(registration.password);
      for (const log of logs) expect(log).not.toHaveBeenCalled();
    },
  );

  it('maps network failures without retaining transport diagnostics', async () => {
    jest.spyOn(global, 'fetch').mockRejectedValue(new Error(`${registration.nic} ${registration.password}`));
    await expect(supabaseAuth.signUp(registration)).rejects.toMatchObject({ kind: 'network', message: 'auth.errors.network' });
  });

  it('maps a signup timeout to the network translation key without retrying', async () => {
    jest.useFakeTimers();
    try {
      const fetch = jest.spyOn(global, 'fetch').mockImplementation((_input, options) => new Promise((_resolve, reject) => {
        options?.signal?.addEventListener('abort', () => reject(new Error('fictional transport diagnostic')));
      }));
      const assertion = expect(supabaseAuth.signUp(registration)).rejects.toMatchObject({ kind: 'timeout', message: 'auth.errors.network' });
      await jest.advanceTimersByTimeAsync(30_000);
      await assertion;
      expect(fetch).toHaveBeenCalledTimes(1);
    } finally { jest.useRealTimers(); }
  });

  it('does not send invalid input or expose validation input in the service error', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    const log = jest.spyOn(console, 'error').mockImplementation(() => undefined);
    let error: unknown;
    try { await supabaseAuth.signUp({ ...registration, confirmPassword: 'Another123' }); } catch (caught) { error = caught; }
    expect(error).toMatchObject({ kind: 'validation', message: 'auth.errors.eligibility' });
    expect(JSON.stringify(error) + String(error)).not.toContain(registration.password);
    expect(JSON.stringify(error) + String(error)).not.toContain(registration.nic);
    expect(fetch).not.toHaveBeenCalled();
    expect(log).not.toHaveBeenCalled();
  });

  it('logs in directly through Supabase without any backend request or setSession call', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    env.apiBaseUrl = undefined;
    expect(await supabaseAuth.logIn({ email: ' user@example.invalid ', password: ' p ' }))
      .toEqual({ id: user.id, email: user.email, name: 'Example User' });
    expect(auth.signInWithPassword).toHaveBeenCalledWith({ email: user.email, password: ' p ' });
    expect(fetch).not.toHaveBeenCalled();
    expect(auth.setSession).not.toHaveBeenCalled();
  });

  it.each([{}, { display_name: '' }, { display_name: '   ', name: 'Legacy name' }, { display_name: 123 }])('falls back to the full email when display_name is absent/invalid (%j)', (metadata) => {
    expect(mapUser({ ...user, user_metadata: metadata } as unknown as SupabaseUser).name).toBe(user.email);
  });

  it('trims display_name without trusting legacy name metadata', () => {
    expect(mapUser({ ...user, user_metadata: { display_name: ' Fictional Nickname ', name: 'Legacy' } } as unknown as SupabaseUser).name).toBe('Fictional Nickname');
  });

  it.each([
    { data: { session: null }, error: null },
    { data: { session: null }, error: new Error('private login diagnostic') },
  ])('does not authenticate without an accepted SDK session', async (result) => {
    auth.signInWithPassword.mockResolvedValue(result);
    await expect(supabaseAuth.logIn({ email: user.email, password: 'test' })).rejects.toMatchObject({ message: expect.not.stringContaining('private') });
  });

  it('restores users, handles no session, and refuses an expired session', async () => {
    expect(await supabaseAuth.getSession()).toMatchObject({ id: user.id });
    auth.getSession.mockResolvedValueOnce({ data: { session: null }, error: null });
    expect(await supabaseAuth.getSession()).toBeNull();
    auth.getSession.mockResolvedValueOnce({ data: { session: { ...session, expires_at: 1 } }, error: null });
    await expect(supabaseAuth.getSession()).rejects.toMatchObject({ kind: 'unauthorized' });
  });

  it('uses the current access token only for explicitly protected requests', async () => {
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue(reply({ ok: true }));
    await authenticatedRequest('/test-protected', z.object({ ok: z.boolean() }));
    expect((fetch.mock.calls[0][1]?.headers as Headers).get('Authorization')).toBe(`Bearer ${session.access_token}`);
    await createApiClient(env.apiBaseUrl).request('/test-public', z.object({ ok: z.boolean() }));
    expect((fetch.mock.calls[1][1]?.headers as Headers).has('Authorization')).toBe(false);
    for (const access_token of [session.refresh_token, 'sb_publishable_test']) {
      auth.getSession.mockResolvedValueOnce({ data: { session: { ...session, access_token } }, error: null });
      await expect(getSupabaseAccessToken()).rejects.toMatchObject({ kind: 'unauthorized' });
    }
  });

  it.each([
    [{ status: 400, code: 'invalid_credentials' }, 'unauthorized', 'auth.errors.credentials'],
    [{ status: 400, code: 'user_not_found' }, 'unauthorized', 'auth.errors.credentials'],
    [{ status: 400, code: 'email_not_confirmed' }, 'email-not-confirmed', 'auth.errors.emailNotConfirmed'],
    [{ status: 429 }, 'rate-limit', 'auth.errors.rateLimit'],
    [{ name: 'AuthRetryableFetchError' }, 'network', 'auth.errors.network'],
    [{ status: 503 }, 'http', 'auth.errors.generic'],
  ])('maps SDK errors to fixed keys (%j)', async (diagnostic, kind, key) => {
    auth.signInWithPassword.mockResolvedValue({ data: { session: null }, error: { ...diagnostic, message: registration.password } });
    let caught: unknown;
    try { await supabaseAuth.logIn({ email: user.email, password: registration.password }); } catch (error) { caught = error; }
    expect(caught).toMatchObject({ kind, message: key });
    expect(loginErrorKey(caught)).toBe(key);
    expect(JSON.stringify(caught) + String(caught)).not.toContain(registration.password);
    expect(caught).not.toHaveProperty('cause');
  });

  it.each(['officer', 'admin', undefined])('signs out a non-traveller on login (%s)', async (role) => {
    auth.signInWithPassword.mockResolvedValue({ data: { session: { ...session, user: { ...user, app_metadata: { role }, user_metadata: { role: 'traveller' } } } }, error: null });
    await expect(supabaseAuth.logIn({ email: user.email, password: 'test' })).rejects.toMatchObject({ kind: 'forbidden', message: 'auth.errors.role' });
    expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' });
  });

  it.each(['officer', 'admin', undefined])('signs out a non-traveller on restore (%s)', async (role) => {
    auth.getSession.mockResolvedValue({ data: { session: { ...session, user: { ...user, app_metadata: { role } } } }, error: null });
    await expect(supabaseAuth.getSession()).rejects.toMatchObject({ kind: 'forbidden', message: 'auth.errors.role' });
    expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' });
  });

  it('times out at 30 seconds and cleans up a late SDK success', async () => {
    jest.useFakeTimers();
    let stop: () => void = () => undefined;
    try {
      let event!: (name: string, value: unknown) => void;
      auth.onAuthStateChange.mockImplementation((callback) => {
        event = callback;
        return { data: { subscription: { unsubscribe: jest.fn() } } };
      });
      jest.spyOn(AppState, 'addEventListener').mockReturnValue({ remove: jest.fn() });
      const listener = jest.fn();
      stop = supabaseAuth.subscribe!(listener);
      let finish!: (value: unknown) => void;
      auth.signInWithPassword.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
      const pending = supabaseAuth.logIn({ email: user.email, password: 'test' });
      const assertion = expect(pending).rejects.toMatchObject({ kind: 'timeout', message: 'auth.errors.network' });
      await jest.advanceTimersByTimeAsync(30_000);
      await assertion;
      event('SIGNED_IN', session);
      finish({ data: { session }, error: null });
      await jest.advanceTimersByTimeAsync(0);
      expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' });
      expect(listener.mock.calls.every(([accepted]) => accepted === null)).toBe(true);
    } finally { stop(); jest.useRealTimers(); }
  });

  it('does not let a stale non-traveller restore sign out a newer login', async () => {
    let finish!: (value: unknown) => void;
    auth.getSession.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    const restore = supabaseAuth.getSession();
    const assertion = expect(restore).rejects.toMatchObject({ kind: 'cancelled' });
    await expect(supabaseAuth.logIn({ email: user.email, password: 'test' })).resolves.toMatchObject({ id: user.id });
    finish({ data: { session: { ...session, user: { ...user, app_metadata: { role: 'officer' } } } }, error: null });
    await assertion;
    expect(auth.signOut).not.toHaveBeenCalled();
  });

  it('handles SDK events and foreground refresh with cleanup', async () => {
    let event: (name: string, value: typeof session | null) => void = () => undefined;
    const unsubscribe = jest.fn(); const remove = jest.fn();
    let change: (state: AppStateStatus) => void = () => undefined;
    auth.onAuthStateChange.mockImplementation((callback) => { event = callback; return { data: { subscription: { unsubscribe } } }; });
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_name, callback) => {
      change = callback; return { remove };
    });
    const listener = jest.fn();
    const stop = supabaseAuth.subscribe!(listener);
    event('INITIAL_SESSION', session); expect(listener).not.toHaveBeenCalled();
    event('SIGNED_IN', session); expect(listener).toHaveBeenLastCalledWith(expect.objectContaining({ id: user.id }));
    event('TOKEN_REFRESHED', session); expect(listener).toHaveBeenLastCalledWith(expect.objectContaining({ id: user.id }));
    event('SIGNED_OUT', null); expect(listener).toHaveBeenLastCalledWith(null);
    change('active'); change('background');
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(auth.startAutoRefresh).toHaveBeenCalled(); expect(auth.stopAutoRefresh).toHaveBeenCalled();
    stop(); expect(remove).toHaveBeenCalled(); expect(unsubscribe).toHaveBeenCalled();
  });

  it('rejects a non-traveller SDK event without publishing the user or losing the role message', async () => {
    let event!: (name: string, value: unknown) => void;
    auth.onAuthStateChange.mockImplementation((callback) => {
      event = callback;
      return { data: { subscription: { unsubscribe: jest.fn() } } };
    });
    jest.spyOn(AppState, 'addEventListener').mockReturnValue({ remove: jest.fn() });
    auth.signOut.mockImplementation(async () => { event('SIGNED_OUT', null); return { error: null }; });
    const listener = jest.fn();
    const stop = supabaseAuth.subscribe!(listener);
    try {
      event('TOKEN_REFRESHED', { ...session, user: { ...user, app_metadata: { role: 'officer' } } });
      await new Promise((resolve) => setTimeout(resolve, 0));
      expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' });
      expect(listener).toHaveBeenLastCalledWith(null, expect.objectContaining({ message: 'auth.errors.role' }));
      expect(listener.mock.calls.every(([accepted]) => accepted === null)).toBe(true);
    } finally { stop(); }
  });

  it('does not install an older login response after logout', async () => {
    let resolve!: (value: unknown) => void;
    let entered!: () => void;
    const started = new Promise<void>((done) => { entered = done; });
    auth.signInWithPassword.mockImplementationOnce(() => { entered(); return new Promise((done) => { resolve = done; }); });
    const pending = supabaseAuth.logIn({ email: user.email, password: 'test' });
    const assertion = expect(pending).rejects.toMatchObject({ kind: 'cancelled' });
    await started;
    const logout = supabaseAuth.logOut();
    resolve({ data: { session }, error: null }); await assertion;
    await logout;
    expect(auth.setSession).not.toHaveBeenCalled();
    expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' });
  });

  it('allows a newer login to complete after rolling back a stale session installation', async () => {
    let event: (name: string, value: typeof session | null) => void = () => undefined;
    auth.onAuthStateChange.mockImplementation((callback) => { event = callback; return { data: { subscription: { unsubscribe: jest.fn() } } }; });
    jest.spyOn(AppState, 'addEventListener').mockReturnValue({ remove: jest.fn() });
    auth.signOut.mockImplementation(async () => { event('SIGNED_OUT', null); return { error: null }; });
    const stop = supabaseAuth.subscribe!(jest.fn());
    let installed!: () => void;
    const entered = new Promise<void>((resolve) => { installed = resolve; });
    let finish!: (value: unknown) => void;
    auth.signInWithPassword.mockImplementationOnce(() => { installed(); return new Promise((resolve) => { finish = resolve; }); });
    const older = supabaseAuth.logIn({ email: user.email, password: 'test' });
    const rejected = expect(older).rejects.toMatchObject({ kind: 'cancelled' });
    await entered;
    const newer = supabaseAuth.logIn({ email: user.email, password: 'test' });
    finish({ data: { session }, error: null });
    await rejected;
    await expect(newer).resolves.toMatchObject({ id: user.id });
    stop();
  });

  it('always uses Supabase authentication regardless of feature-data selection', () => {
    expect(selectServices('api').auth).toBe(supabaseAuth);
    expect(selectServices('mock').auth).toBe(supabaseAuth);
    expect(selectServices('mock').safetyMap).toBe(testServices.safetyMap);
    expect(selectServices('mock').contacts).not.toBe(testServices.contacts);
  });

  describe('email confirmation', () => {
    it('reports an unconfirmed email on login so the app can ask for the code', async () => {
      auth.signInWithPassword.mockResolvedValueOnce({ data: { session: null },
        error: { status: 400, code: 'email_not_confirmed', message: 'private upstream detail' } });
      await expect(supabaseAuth.logIn({ email: user.email, password: 'Fictional123' }))
        .rejects.toMatchObject({ kind: 'email-not-confirmed', message: 'auth.errors.emailNotConfirmed' });
    });

    it('still does not distinguish unknown email from a wrong password', async () => {
      auth.signInWithPassword.mockResolvedValueOnce({ data: { session: null },
        error: { status: 400, code: 'invalid_credentials', message: 'x' } });
      await expect(supabaseAuth.logIn({ email: user.email, password: 'wrong' }))
        .rejects.toMatchObject({ kind: 'unauthorized', message: 'auth.errors.credentials' });
    });

    it('confirms with the code, ignoring spaces, and signs in', async () => {
      auth.verifyOtp.mockResolvedValueOnce({ data: { session, user }, error: null });
      expect(await supabaseAuth.verifyEmail({ email: ` ${user.email} `, code: '123 456' }))
        .toEqual({ id: user.id, email: user.email, name: 'Example User' });
      expect(auth.verifyOtp).toHaveBeenCalledWith({ email: user.email, token: '123456', type: 'email' });
      expect(auth.setSession).not.toHaveBeenCalled();
    });

    it.each(['', '12345', 'abcdef', '12345678901'])('rejects a malformed code (%j) without calling Supabase', async (code) => {
      await expect(supabaseAuth.verifyEmail({ email: user.email, code }))
        .rejects.toMatchObject({ kind: 'validation', message: 'auth.errors.code' });
      expect(auth.verifyOtp).not.toHaveBeenCalled();
    });

    it.each([
      [{ status: 403, code: 'otp_expired' }, 'validation', 'auth.errors.code'],
      [{ status: 429, code: 'over_request_rate_limit' }, 'rate-limit', 'auth.errors.codeRateLimit'],
      [{ status: 0, name: 'AuthRetryableFetchError' }, 'network', 'auth.errors.network'],
    ])('maps a failed confirmation (%j) to a fixed message', async (error, kind, message) => {
      auth.verifyOtp.mockResolvedValueOnce({ data: { session: null, user: null }, error: { ...error, message: 'private detail' } });
      await expect(supabaseAuth.verifyEmail({ email: user.email, code: '123456' })).rejects.toMatchObject({ kind, message });
    });

    it('refuses a confirmed session for a non-traveller account', async () => {
      const officer = { ...session, user: { ...user, app_metadata: { role: 'officer' } } };
      auth.verifyOtp.mockResolvedValueOnce({ data: { session: officer, user: officer.user }, error: null });
      await expect(supabaseAuth.verifyEmail({ email: user.email, code: '123456' }))
        .rejects.toMatchObject({ kind: 'forbidden', message: 'auth.errors.role' });
      expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' });
    });

    it('sends a new signup code', async () => {
      auth.resend.mockResolvedValueOnce({ data: {}, error: null });
      await supabaseAuth.resendEmailCode(` ${user.email} `);
      expect(auth.resend).toHaveBeenCalledWith({ type: 'signup', email: user.email });
    });

    it('maps resend limits and other failures without upstream text', async () => {
      auth.resend.mockResolvedValueOnce({ data: {}, error: { status: 429, code: 'over_email_send_rate_limit', message: 'x' } });
      await expect(supabaseAuth.resendEmailCode(user.email)).rejects.toMatchObject({ kind: 'rate-limit', message: 'auth.errors.codeRateLimit' });
      auth.resend.mockResolvedValueOnce({ data: {}, error: { status: 400, code: 'validation_failed', message: 'x' } });
      await expect(supabaseAuth.resendEmailCode(user.email)).rejects.toMatchObject({ message: 'auth.errors.generic' });
    });
  });
});
