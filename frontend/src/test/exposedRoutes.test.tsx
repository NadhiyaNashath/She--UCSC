import { fireEvent, screen, within } from '@testing-library/react-native';

import { SafetyMapScreen } from '../features/safety';
import { quieterTime } from '../features/safety/utils/quieterTime';
import i18n from '../i18n';
import type { RouteComparisonRequest } from '../services/contracts';
import { journeySessionSchema } from '../services/contracts/journeys';
import { routeComparisonResultSchema } from '../services/contracts/safetyMap';
import { testServices } from './fakes/services';
import { renderWithProviders } from './renderWithProviders';

// Gap 4: every route is exposed.

const wireRoute = {
  id: 'route-1', role: 'fastest', time_minutes: 12, distance_km: 1, extra_minutes: 0, exposure_count: 1,
  exposure_score: 20, recommended: false, reasoning: 'x',
  geometry: [{ lat: 6.9, lng: 79.85 }, { lat: 6.91, lng: 79.85 }], incident_categories: [], safety_concerns: [],
};

const wireComparison = (extra: Record<string, unknown> = {}, route: Record<string, unknown> = wireRoute) => ({
  country: 'lk', region: 'lk', mode: 'walk', time_period: 'night', routes: [route],
  recommended_route_id: null, lowest_exposure_route_id: 'route-1', clear_route_id: null,
  origin_in_reported_area: false, destination_in_reported_area: false, evidence_level: 'limited',
  uses_street_network: true, pedestrian_profile_available: false, hotspot_data_available: true,
  reason_codes: [], reasoning: 'x', advice: { case_id: 'abc', status: 'pending' }, ...extra,
});

const NIGHT_HEAVY = { morning: 2, afternoon: 4, evening: 6, night: 9, late_night: 9 };

describe('every route exposed: wire contract', () => {
  it('reads the flag, the time compared for, and the counts per time of day', () => {
    const result = routeComparisonResultSchema.parse(wireComparison(
      { all_routes_exposed: true }, { ...wireRoute, reports_by_time: NIGHT_HEAVY }));
    expect(result.allRoutesExposed).toBe(true);
    expect(result.timePeriod).toBe('night');
    expect(result.routes[0].reportsByTime).toEqual(NIGHT_HEAVY);
  });

  it('treats an older backend as not exposed, with no counts', () => {
    const result = routeComparisonResultSchema.parse(wireComparison());
    expect(result.allRoutesExposed).toBe(false);
    expect(result.routes[0].reportsByTime).toBeNull();
  });

  it('reads overdue from the journey, and an older backend as not overdue', () => {
    const journey = { id: 'j', country: 'lk', region: 'lk', status: 'active', started_at: 'a', expires_at: 'b',
      sharing: true, share_expires_at: null };
    expect(journeySessionSchema.parse({ ...journey, overdue: true }).overdue).toBe(true);
    expect(journeySessionSchema.parse(journey).overdue).toBe(false);
  });
});

describe('a time of day with fewer reports', () => {
  it('names another time only when it has clearly fewer reports than the one chosen', () => {
    expect(quieterTime(NIGHT_HEAVY, 'night')).toEqual({ kind: 'other', period: 'morning', count: 2, chosenCount: 9 });
    // One report apart is not worth pointing to.
    expect(quieterTime({ ...NIGHT_HEAVY, night: 3 }, 'night')).toBeNull();
    // Already the quietest.
    expect(quieterTime(NIGHT_HEAVY, 'morning')).toBeNull();
  });

  it('says when reports are most and fewest when any time was chosen', () => {
    expect(quieterTime(NIGHT_HEAVY, 'all')).toEqual(
      { kind: 'spread', period: 'morning', count: 2, busiest: 'night', busiestCount: 9 });
    expect(quieterTime({ morning: 3, afternoon: 3, evening: 4, night: 4, late_night: 4 }, 'all')).toBeNull();
  });

  it('says nothing without counts', () => {
    expect(quieterTime(null, 'night')).toBeNull();
    expect(quieterTime({ night: 5 }, 'night')).toBeNull();
  });
});

async function searchAndPick(testID: string, query: string, placeName: string) {
  await fireEvent(screen.getByTestId(testID), 'focus');
  await fireEvent.changeText(screen.getByTestId(testID), query);
  await fireEvent.press(await screen.findByText(placeName, {}, { timeout: 3000 }));
}

function exposedComparisons() {
  const requests: RouteComparisonRequest[] = [];
  const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
  jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => {
    requests.push(request);
    const result = await compare(request);
    return {
      ...result, allRoutesExposed: true, timePeriod: request.timePeriod,
      routes: result.routes.map((route) => ({ ...route, reportsByTime: NIGHT_HEAVY })),
    };
  });
  return requests;
}

async function compareNight() {
  const view = await renderWithProviders(<SafetyMapScreen />);
  await screen.findByTestId('about-map');
  await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
  await searchAndPick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
  await fireEvent.press(screen.getByTestId('time-select'));
  await fireEvent.press(await screen.findByText('Night'));
  await fireEvent.press(screen.getByText('Compare routes'));
  await screen.findByText('Fastest route');
  return view;
}

describe('every route exposed: the support card', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('is shown in place of the one-line notice, folded, and opens to a quieter time to compare', async () => {
    const requests = exposedComparisons();
    const { queryClient } = await compareNight();

    const card = await screen.findByTestId('exposed-route-support');
    expect(within(card).getByText('No route avoids every reported area')).toBeTruthy();
    // Folded to its title until opened.
    expect(within(card).queryByTestId('exposed-details')).toBeNull();
    await fireEvent.press(within(card).getByTestId('exposed-toggle'));
    expect(within(card).getByText(/Fewer reports on this route in the morning: 2, against 9/)).toBeTruthy();
    expect(within(card).getByText('Fewer reports does not mean no risk.')).toBeTruthy();
    // Sharing stays on the journey card; police stations stay on the map.
    expect(within(card).queryByText(/share/i)).toBeNull();
    expect(within(card).queryByText(/police station/)).toBeNull();
    // Said once: the card replaces the notice in the route list.
    expect(screen.getAllByText('No route avoids every reported area')).toHaveLength(1);

    await fireEvent.press(within(card).getByTestId('exposed-compare-time'));
    expect(requests.at(-1)?.timePeriod).toBe('morning');
    queryClient.clear();
  });

  it('is not shown when a route avoids the areas', async () => {
    const { queryClient } = await compareNight();
    expect(screen.queryByTestId('exposed-route-support')).toBeNull();
    queryClient.clear();
  });
});
