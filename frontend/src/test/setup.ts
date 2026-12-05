// Deterministic public settings only. No local .env files are read by tests.
process.env.EXPO_PUBLIC_DATA_MODE = 'mock';
process.env.EXPO_PUBLIC_SUPABASE_URL = '';
process.env.EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY = '';
process.env.EXPO_PUBLIC_API_BASE_URL = '';
process.env.EXPO_PUBLIC_API_PREFIX = '';
process.env.EXPO_PUBLIC_APP_URL = '';

jest.mock('react-native-safe-area-context', () =>
  jest.requireActual('react-native-safe-area-context/jest/mock').default);

jest.mock('expo-localization', () => ({
  getLocales: () => [{ languageCode: 'en', languageTag: 'en-LK' }],
}));

// Font assets/native loading are outside the JS rendering tests.
jest.mock('expo-font', () => ({
  isLoaded: () => true,
  isLoading: () => false,
  loadAsync: jest.fn(async () => undefined),
}));

// Native map and location modules are outside the JS rendering tests.
jest.mock('react-native-maps', () => {
  const React = require('react');
  const { Pressable, View } = require('react-native');
  const stub = (name: string) =>
    function MapStub(props: Record<string, unknown>) {
      return React.createElement(View, { testID: name, ...props }, props.children as never);
    };
  // MapView is a Pressable stub so map taps can be exercised in tests.
  function MapViewStub(props: Record<string, unknown>) {
    return React.createElement(Pressable, { testID: 'MapView', ...props }, props.children as never);
  }
  return {
    __esModule: true,
    default: MapViewStub,
    Marker: stub('Marker'),
    Circle: stub('Circle'),
    Polyline: stub('Polyline'),
  };
});

jest.mock('expo-location', () => ({
  Accuracy: { Balanced: 3, High: 4 },
  requestForegroundPermissionsAsync: jest.fn(async () => ({ granted: false })),
  getCurrentPositionAsync: jest.fn(async () => ({ coords: { latitude: 0, longitude: 0 } })),
  watchPositionAsync: jest.fn(async () => ({ remove: jest.fn() })),
}));

// The microphone stream is native. Tests push fictional PCM buffers through
// `__voiceTest.onBuffer`; the file-recording methods exist only so tests can prove they are never called.
jest.mock('expo-audio', () => {
  const voiceTest: { onBuffer?: (buffer: unknown) => void; stream: Record<string, jest.Mock> } = {
    stream: {
      start: jest.fn(async () => undefined),
      stop: jest.fn(),
      startFileRecordingAsync: jest.fn(async () => ({ uri: 'file://never' })),
      stopFileRecordingAsync: jest.fn(async () => undefined),
    },
  };
  return {
    __voiceTest: voiceTest,
    requestRecordingPermissionsAsync: jest.fn(async () => ({ granted: true, status: 'granted' })),
    setAudioModeAsync: jest.fn(async () => undefined),
    useAudioStream: (options: { onBuffer?: (buffer: unknown) => void } = {}) => {
      voiceTest.onBuffer = options.onBuffer;
      return { stream: voiceTest.stream, isStreaming: false };
    },
  };
});

jest.mock('expo-keep-awake', () => ({
  activateKeepAwakeAsync: jest.fn(async () => undefined),
  deactivateKeepAwake: jest.fn(async () => undefined),
}));

// Secure storage is native. An in-memory stand-in keeps the test account fixtures deterministic, and every test
// starts with nothing stored.
const mockSecureStore = new Map<string, string>();
jest.mock('expo-secure-store', () => ({
  getItemAsync: jest.fn(async (key: string) => mockSecureStore.get(key) ?? null),
  setItemAsync: jest.fn(async (key: string, value: string) => { mockSecureStore.set(key, value); }),
  deleteItemAsync: jest.fn(async (key: string) => { mockSecureStore.delete(key); }),
}));
beforeEach(() => { mockSecureStore.clear(); });

// Test-only auth injection. Production always selects Supabase.
jest.mock('../services', () => {
  const actual = jest.requireActual('../services');
  const { testServices } = jest.requireActual('./fakes/services');
  return { ...actual, services: testServices };
});
