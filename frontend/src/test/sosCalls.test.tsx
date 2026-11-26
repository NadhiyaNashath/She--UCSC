import { act, fireEvent, renderHook, screen, waitFor } from '@testing-library/react-native';
import * as Location from 'expo-location';
import { Linking } from 'react-native';

import { RootNavigator } from '../app/navigation/RootNavigator';
import { env } from '../config/env';
import { useEmergencyCall } from '../features/emergency/hooks/useEmergencyCall';
import i18n from '../i18n';
import { apiContacts } from '../services/api/contacts';
import { getSosCallTarget } from '../services/api/sos';
import { getSupabaseClient } from '../services/auth/supabaseClient';
import { testServices } from './fakes/services';
import { renderWithProviders } from './renderWithProviders';

jest.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: jest.fn() }));

const OWNER = '11111111-1111-4111-8111-111111111111';
const ID = '33333333-3333-4333-8333-333333333333';
const OTHER = '44444444-4444-4444-8444-444444444444';
const target = { contact_id: ID, name: 'Test contact', phone: '+94771234567' };
const session = { user: { id: OWNER }, access_token: 'test-access', refresh_token: 'test-refresh',
  expires_at: Math.floor(Date.now() / 1000) + 3600 };
const getSession = jest.fn();

function response(body: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, text: async () => JSON.stringify(body) } as Response;
}

describe('SOS calls using backend-owned contacts', () => {
  const original = { ...env };
  let openURL: jest.SpyInstance;
  beforeEach(async () => {
    jest.clearAllMocks();
    await i18n.changeLanguage('en');
    env.apiBaseUrl = 'https://api.example.invalid';
    env.apiPrefix = '';
    getSession.mockReset().mockResolvedValue({ data: { session }, error: null });
    jest.mocked(getSupabaseClient).mockReturnValue({ auth: { getSession } } as unknown as ReturnType<typeof getSupabaseClient>);
    jest.spyOn(global, 'fetch').mockRejectedValue(new Error('Unexpected request'));
    openURL = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    jest.mocked(Location.requestForegroundPermissionsAsync).mockClear();
  });
  afterEach(() => { Object.assign(env, original); jest.restoreAllMocks(); });

  it('loads the selected number with a user token and no location or request body', async () => {
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue(response(target));
    expect(await getSosCallTarget(ID, { userId: OWNER })).toEqual(target);
    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe(`https://api.example.invalid/sos/call-target/${ID}`);
    expect((options?.headers as Headers).get('Authorization')).toBe('Bearer test-access');
    expect(options?.body).toBeUndefined();
    expect(options?.cache).toBe('no-store');
    expect(openURL).not.toHaveBeenCalled();
  });

  it.each([
    { ...target, contact_id: OTHER }, { ...target, phone: '119' },
    { ...target, phone: 'tel:+94771234567' }, { ...target, phone: '+94771234567;123' },
  ])('never dials a mismatched or malformed server target', async (body) => {
    jest.spyOn(global, 'fetch').mockResolvedValue(response(body));
    const { result, unmount } = await renderHook(() => useEmergencyCall(OWNER));
    await expect(result.current(ID)).rejects.toMatchObject({ kind: 'invalid-response' });
    expect(openURL).not.toHaveBeenCalled();
    await unmount();
  });

  it.each([401, 403, 404, 503])('never dials when the backend responds %i', async (status) => {
    jest.spyOn(global, 'fetch').mockResolvedValue(response({ detail: 'Unavailable' }, status));
    const { result, unmount } = await renderHook(() => useEmergencyCall(OWNER));
    await expect(result.current(ID)).rejects.toMatchObject({ status });
    expect(openURL).not.toHaveBeenCalled();
    await unmount();
  });

  it('cancels the call when the account changes during target lookup', async () => {
    jest.spyOn(global, 'fetch').mockImplementation(async () => {
      getSession.mockResolvedValue({ data: { session: { ...session, user: { id: OTHER } } }, error: null });
      return response(target);
    });
    const { result, unmount } = await renderHook(() => useEmergencyCall(OWNER));
    await expect(result.current(ID)).rejects.toMatchObject({ kind: 'cancelled' });
    expect(openURL).not.toHaveBeenCalled();
    await unmount();
  });

  it('cancels a delayed call when the screen closes', async () => {
    let complete!: (value: Response) => void;
    const fetch = jest.spyOn(global, 'fetch').mockImplementation(() => new Promise((resolve) => { complete = resolve; }));
    const { result, unmount } = await renderHook(() => useEmergencyCall(OWNER));
    const attempt = result.current(ID);
    const rejected = expect(attempt).rejects.toMatchObject({ kind: 'cancelled' });
    await waitFor(() => { expect(fetch).toHaveBeenCalledTimes(1); });
    await unmount();
    complete(response(target));
    await rejected;
    expect(openURL).not.toHaveBeenCalled();
  });

  it('opens only the newest call target after repeated presses', async () => {
    let complete!: (value: Response) => void;
    const fetch = jest.spyOn(global, 'fetch')
      .mockImplementationOnce(() => new Promise((resolve) => { complete = resolve; }))
      .mockResolvedValueOnce(response({ ...target, contact_id: OTHER, phone: '+94112345678' }));
    const { result, unmount } = await renderHook(() => useEmergencyCall(OWNER));
    const first = result.current(ID);
    const rejected = expect(first).rejects.toMatchObject({ kind: 'cancelled' });
    await waitFor(() => { expect(fetch).toHaveBeenCalledTimes(1); });
    await result.current(OTHER);
    complete(response(target));
    await rejected;
    expect(openURL).toHaveBeenCalledTimes(1);
    expect(openURL).toHaveBeenCalledWith('tel:+94112345678');
    await unmount();
  });

  it('connects the real contact adapter and SOS screen, dialing only after Call is pressed', async () => {
    jest.spyOn(testServices.contacts, 'list').mockImplementation(apiContacts.list);
    getSession.mockImplementation(async () => ({ data: { session: {
      ...session, user: await testServices.auth.getSession(),
    } }, error: null }));
    const fetch = jest.spyOn(global, 'fetch').mockImplementation(async (url) => {
      if (url === 'https://api.example.invalid/emergency-contacts') {
        return response([{ id: ID, slot: 0, name: target.name, phone: target.phone }]);
      }
      if (url === `https://api.example.invalid/sos/call-target/${ID}`) {
        // The backend may have a newer saved number than the list on screen.
        return response({ ...target, phone: '+94112345678' });
      }
      throw new Error('Unexpected request');
    });
    const { queryClient } = await renderWithProviders(<RootNavigator />);
    await fireEvent.press(await screen.findByLabelText('SOS. Emergency help'));
    const call = await screen.findByText('Call');
    expect(openURL).not.toHaveBeenCalled();
    expect(fetch.mock.calls.every(([url]) => url === 'https://api.example.invalid/emergency-contacts')).toBe(true);
    await fireEvent.press(call);
    await waitFor(() => { expect(openURL).toHaveBeenCalledWith('tel:+94112345678'); });
    expect(openURL).toHaveBeenCalledTimes(1);
    expect(Location.requestForegroundPermissionsAsync).not.toHaveBeenCalled();
    expect(fetch.mock.calls.every(([, options]) => options?.body === undefined)).toBe(true);
    await act(async () => { queryClient.clear(); });
  });
});
