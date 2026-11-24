import { parseEnvironment } from '../config/env';
import { mapsConfig } from '../config/maps';

describe('public configuration', () => {
  it('defaults to mock mode without a backend URL', () => {
    expect(parseEnvironment({})).toEqual({ dataMode: 'mock', apiPrefix: '' });
    expect(parseEnvironment({ dataMode: ' ', apiBaseUrl: '' })).toEqual({ dataMode: 'mock', apiPrefix: '' });
  });

  it('allows explicit API mode before a backend URL exists', () => {
    expect(parseEnvironment({ dataMode: 'api' })).toEqual({ dataMode: 'api', apiPrefix: '' });
  });


  it('rejects invalid modes and private credential-bearing URLs without echoing them', () => {
    expect(() => parseEnvironment({ dataMode: 'other' })).toThrow('Invalid public app configuration');
    expect(() => parseEnvironment({ apiBaseUrl: 'https://example.invalid/?token=synthetic' }))
      .toThrow('Invalid public app configuration');
    expect(() => parseEnvironment({ apiBaseUrl: 'file:///example' })).toThrow();
  });

  it('takes the SOS tracking address as a web origin', () => {
    expect(parseEnvironment({ publicAppUrl: 'https://web.example.invalid' }).publicAppUrl)
      .toBe('https://web.example.invalid');
    expect(() => parseEnvironment({ publicAppUrl: 'https://web.example.invalid/track' })).toThrow();
  });

  it('uses a valid country overview without incident data', () => {
    expect(mapsConfig.provider).toBe('platform-default');
    expect(mapsConfig.initialRegion.latitude).toBeGreaterThan(5);
    expect(mapsConfig.initialRegion.latitude).toBeLessThan(10);
  });

  it('accepts an optional API prefix and trims its trailing slashes', () => {
    expect(parseEnvironment({ apiPrefix: ' /gateway/v2/ ' }).apiPrefix).toBe('/gateway/v2');
    expect(parseEnvironment({ apiPrefix: '/' }).apiPrefix).toBe('');
  });

  it.each(['api/v1', '//other.example.invalid', 'https://other.example.invalid', '/api?key=value', '/api#fragment', '/api/../private', '/api\\private'])(
    'rejects a prefix that is not a plain absolute path (%s)', (apiPrefix) => {
      expect(() => parseEnvironment({ apiPrefix })).toThrow('Invalid public app configuration');
    },
  );
});
