import { fireEvent, screen } from '@testing-library/react-native';

import { SafetyMapScreen } from '../features/safety';
import i18n from '../i18n';
import type { HelpPoint } from '../services/contracts';
import { routeComparisonResultSchema } from '../services/contracts/safetyMap';
import { testServices } from './fakes/services';
import { renderWithProviders } from './renderWithProviders';

const wireRoute = {
  id: 'route-1', role: 'fastest', time_minutes: 12, distance_km: 1, extra_minutes: 0, exposure_count: 0,
  exposure_score: 0, recommended: false, reasoning: 'x',
  geometry: [{ lat: 6.9, lng: 79.85 }, { lat: 6.91, lng: 79.85 }], incident_categories: [], safety_concerns: [],
};

const wireComparison = (route: Record<string, unknown>) => ({
  country: 'lk', region: 'lk', mode: 'walk', time_period: 'night', routes: [route],
  recommended_route_id: null, lowest_exposure_route_id: null, clear_route_id: null,
  origin_in_reported_area: false, destination_in_reported_area: false, evidence_level: 'limited',
  uses_street_network: true, pedestrian_profile_available: false, hotspot_data_available: true,
  reason_codes: [], reasoning: 'x', advice: { case_id: 'abc', status: 'pending' },
});

const STATIONS: HelpPoint[] = [
  { kind: 'police', name: 'Halfway Police Station', coordinate: { latitude: 6.905, longitude: 79.851 },
    metresFromRoute: 120, kmFromStart: 0.5 },
  { kind: 'police', name: null, coordinate: { latitude: 6.908, longitude: 79.849 },
    metresFromRoute: 40, kmFromStart: 0.9 },
];

describe('police stations: wire contract', () => {
  it('maps stations near a route into map coordinates', () => {
    const result = routeComparisonResultSchema.parse(wireComparison({ ...wireRoute, help_points: [
      { kind: 'police', name: 'Halfway Police Station', lat: 6.905, lng: 79.851, metres_from_route: 120,
        km_from_start: 0.5 },
    ] }));
    expect(result.routes[0].helpPoints).toEqual([STATIONS[0]]);
  });

  it('treats an older backend without stations as none', () => {
    expect(routeComparisonResultSchema.parse(wireComparison(wireRoute)).routes[0].helpPoints).toEqual([]);
  });

  it('accepts only police stations', () => {
    const shop = { kind: 'shop', name: 'Shop', lat: 6.9, lng: 79.85, metres_from_route: 10, km_from_start: 0 };
    expect(routeComparisonResultSchema.safeParse(wireComparison({ ...wireRoute, help_points: [shop] })).success)
      .toBe(false);
  });
});

async function searchAndPick(testID: string, query: string, placeName: string) {
  await fireEvent(screen.getByTestId(testID), 'focus');
  await fireEvent.changeText(screen.getByTestId(testID), query);
  await fireEvent.press(await screen.findByText(placeName, {}, { timeout: 3000 }));
}

describe('police stations on the map', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('marks those near the chosen route only, and counts them on every route card', async () => {
    const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
    jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => {
      const result = await compare(request);
      return { ...result, routes: result.routes.map((route) => ({ ...route, helpPoints: STATIONS })) };
    });
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');

    const routeCards = screen.getAllByLabelText(/\. \d+ min/).length;
    expect(routeCards).toBeGreaterThan(1);
    // Every route says how many stations it passes; only the chosen one's are drawn.
    expect(screen.getAllByText('2 police stations nearby')).toHaveLength(routeCards);
    const markers = screen.getAllByTestId('help-point');
    expect(markers).toHaveLength(2);
    expect(markers.map((marker) => marker.props.title)).toEqual(['Halfway Police Station', 'Police station']);
    expect(markers[0].props.description).toBe('120 m from the route · OpenStreetMap');
    queryClient.clear();
  });

  it('shows nothing extra when no station is near any route', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');
    expect(screen.queryAllByTestId('help-point')).toHaveLength(0);
    expect(screen.queryByText(/police station/)).toBeNull();
    queryClient.clear();
  });
});
