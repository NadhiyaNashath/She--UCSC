import { screen } from '@testing-library/react-native';

import { SafetyMapScreen } from '../features/safety';
import i18n from '../i18n';
import { journeyConfigSchema } from '../services/contracts/safetyMap';
import { testServices } from './fakes/services';
import { renderWithProviders } from './renderWithProviders';


const WIRE = {
  country: 'lk',
  map_region: {
    bounding_box: { south: 5.8, west: 79.5, north: 9.9, east: 82.0 },
    default_centre: { lat: 7.8731, lng: 80.7718 },
    default_zoom: 7,
  },
  enabled_travel_modes: ['walk', 'drive'],
  enabled_languages: ['si', 'ta', 'en'],
  default_language: 'si',
};

describe('journey config from the country record', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('maps the country record into the map start view and travel modes', () => {
    const config = journeyConfigSchema.parse(WIRE);
    expect(config.initialRegion.latitude).toBe(7.8731);
    expect(config.initialRegion.longitude).toBe(80.7718);
    expect(config.initialRegion.latitudeDelta).toBeCloseTo(4.1);
    expect(config.initialRegion.longitudeDelta).toBeCloseTo(2.5);
    expect(config.travelModes).toEqual(['walk', 'drive']);
  });

  it('leaves out a travel mode the app does not know rather than guessing', () => {
    const config = journeyConfigSchema.parse({ ...WIRE, enabled_travel_modes: ['walk', 'cycle'] });
    expect(config.travelModes).toEqual(['walk']);
  });

  it('offers no walk/drive toggle when the country only enables walking', async () => {
    jest.spyOn(testServices.safetyMap, 'getJourneyConfig').mockResolvedValue(
      journeyConfigSchema.parse({ ...WIRE, enabled_travel_modes: ['walk'] }));
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByText('About this information');
    expect(screen.queryByLabelText('Drive')).toBeNull();
    queryClient.clear();
  });

  it('keeps the toggle when both modes are enabled', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByText('About this information');
    // The chosen mode is named on screen; the other shows only its icon.
    expect(await screen.findByLabelText('Drive')).toBeTruthy();
    expect(screen.getByText('Walk')).toBeTruthy();
    expect(screen.queryByText('Drive')).toBeNull();
    queryClient.clear();
  });
});
