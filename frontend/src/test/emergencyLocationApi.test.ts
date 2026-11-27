import { env } from '../config/env';
import { emergencyLocation } from '../services/api/emergencyLocation';
import { getSupabaseClient } from '../services/auth/supabaseClient';

jest.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: jest.fn() }));

const OWNER = '11111111-1111-4111-8111-111111111111';
const TOKEN = 'A'.repeat(43);
const OTHER_TOKEN = 'B'.repeat(43);
const fix = { position: { latitude: 6.9, longitude: 79.8 }, accuracy_m: 12 };
const now = Date.now();
const share = { ...fix, share_id: TOKEN, updated_at: new Date(now).toISOString(),
  expires_at: new Date(now + 1_800_000).toISOString() };
const getSession = jest.fn();

function response(body: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status,
    text: async () => body === undefined ? '' : JSON.stringify(body) } as Response;
}

describe('authenticated emergency-location API', () => {
  const original = { ...env };
  beforeEach(() => {
    jest.clearAllMocks();
    env.apiBaseUrl = 'https://api.example.invalid';
    env.apiPrefix = '';
    getSession.mockReset().mockResolvedValue({ data: { session: {
      user: { id: OWNER }, access_token: 'test-access', refresh_token: 'test-refresh',
      expires_at: Date.now() / 1000 + 3600,
    } }, error: null });
    jest.mocked(getSupabaseClient).mockReturnValue({ auth: { getSession } } as unknown as ReturnType<typeof getSupabaseClient>);
    jest.spyOn(global, 'fetch').mockRejectedValue(new Error('Unexpected request'));
  });
  afterEach(() => { Object.assign(env, original); jest.restoreAllMocks(); });

  it('creates, updates and stops a share with the current user token', async () => {
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValueOnce(response(share, 201))
      .mockResolvedValueOnce(response(share)).mockResolvedValueOnce(response(undefined, 204));
    expect(await emergencyLocation.start(OWNER, fix)).toEqual(share);
    expect(await emergencyLocation.update(OWNER, TOKEN, fix)).toEqual(share);
    await emergencyLocation.end(OWNER, TOKEN);
    expect(fetch.mock.calls.map(([url, options]) => [url, options?.method])).toEqual([
      ['https://api.example.invalid/emergency-location-shares', 'POST'],
      [`https://api.example.invalid/emergency-location-shares/${TOKEN}`, 'PATCH'],
      [`https://api.example.invalid/emergency-location-shares/${TOKEN}`, 'DELETE'],
    ]);
    for (const [, options] of fetch.mock.calls) {
      expect((options?.headers as Headers).get('Authorization')).toBe('Bearer test-access');
      expect(options?.cache).toBe('no-store');
      expect(options?.redirect).toBe('error');
    }
    expect(JSON.parse(fetch.mock.calls[0][1]?.body as string)).toEqual(fix);
    expect(fetch.mock.calls[2][1]?.body).toBeUndefined();
  });

  it.each([
    { ...fix, accuracy_m: -1 }, { ...fix, accuracy_m: 100001 },
    { ...fix, position: { latitude: 91, longitude: 79.8 } },
    { ...fix, position: { latitude: 6.9, longitude: NaN } },
  ])('rejects invalid GPS before requesting the backend', async (input) => {
    const fetch = jest.spyOn(global, 'fetch');
    await expect(emergencyLocation.start(OWNER, input)).rejects.toMatchObject({ kind: 'validation' });
    expect(fetch).not.toHaveBeenCalled();
  });

  it('rejects invalid capability identifiers before sending them', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    await expect(emergencyLocation.update(OWNER, 'invalid', fix)).rejects.toMatchObject({ kind: 'validation' });
    await expect(emergencyLocation.end(OWNER, 'invalid')).rejects.toMatchObject({ kind: 'validation' });
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([
    { ...share, share_id: 'short' }, { ...share, accuracy_m: 100001 },
    { ...share, position: { latitude: 6.9, longitude: 181 } },
    { ...share, expires_at: new Date(now + 1_800_001).toISOString() },
    { ...share, expires_at: share.updated_at }, { ...share, user_id: OWNER },
  ])('rejects malformed or overlong server shares', async (body) => {
    jest.spyOn(global, 'fetch').mockResolvedValue(response(body, 201));
    await expect(emergencyLocation.start(OWNER, fix)).rejects.toMatchObject({ kind: 'invalid-response' });
  });

  it('never accepts a different share in an update response', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValue(response({ ...share, share_id: OTHER_TOKEN }));
    await expect(emergencyLocation.update(OWNER, TOKEN, fix)).rejects.toMatchObject({ kind: 'invalid-response' });
  });

  it('treats an already-revoked share as successfully stopped', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValue(response({ detail: 'Unavailable' }, 404));
    await expect(emergencyLocation.end(OWNER, TOKEN)).resolves.toBeUndefined();
  });

  it('does not retry a failed write or expose provider diagnostics', async () => {
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue(response({ detail: 'private-provider-detail' }, 503));
    await expect(emergencyLocation.start(OWNER, fix)).rejects.toMatchObject({ kind: 'server' });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it('does not publish a previous user location with a different account token', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    await expect(emergencyLocation.start('previous-user', fix)).rejects.toMatchObject({ kind: 'cancelled' });
    expect(fetch).not.toHaveBeenCalled();
  });
});
