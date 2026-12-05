import { selectServices } from '../services';
import { getSupabaseAccessToken } from '../services/auth/accessToken';

jest.mock('../config/env', () => {
  const actual = jest.requireActual('../config/env');
  return { ...actual, env: { ...actual.env, apiBaseUrl: 'https://api.example.invalid' } };
});
jest.mock('../services/auth/accessToken', () => ({
  ...jest.requireActual('../services/auth/accessToken'),
  getSupabaseAccessToken: jest.fn(),
}));

const token = getSupabaseAccessToken as jest.Mock;
const request = {
  origin: { latitude: 6.9271, longitude: 79.8612 }, destination: { latitude: 6.9101, longitude: 79.8654 },
  travelMode: 'walk' as const, timePeriod: 'night' as const,
};

// Route advice is written only for a signed-in traveller, so the session goes with the request.
describe('route comparison and the session', () => {
  const sent: (string | null)[] = [];
  beforeEach(() => {
    sent.length = 0;
    jest.spyOn(global, 'fetch').mockImplementation(async (_url, init) => {
      sent.push(new Headers(init?.headers).get('Authorization'));
      return new Response('{}', { status: 503 });
    });
  });
  afterEach(() => { jest.restoreAllMocks(); });

  it('sends the access token when there is a session', async () => {
    token.mockResolvedValue('fictional-access-token');
    await expect(selectServices('api').safetyMap.compareRoutes(request)).rejects.toThrow();
    expect(sent).toEqual(['Bearer fictional-access-token']);
  });

  it('still compares routes without one', async () => {
    token.mockRejectedValue(new Error('no session'));
    await expect(selectServices('api').safetyMap.compareRoutes(request)).rejects.toThrow();
    expect(sent).toEqual([null]);
  });
});
