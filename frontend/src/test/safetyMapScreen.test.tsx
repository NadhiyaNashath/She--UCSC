import { fireEvent, screen, waitFor } from '@testing-library/react-native';
import { Keyboard } from 'react-native';

import { SafetyMapScreen } from '../features/safety';
import { TIME_RECOMPARE_MS } from '../features/safety/screens/SafetyMapScreen';
import { currentTimePeriod } from '../features/safety/utils/currentTimePeriod';
import i18n from '../i18n';
import { testServices } from './fakes/services';
import { renderWithProviders } from './renderWithProviders';


async function search(testID: string, query: string) {
  await fireEvent(screen.getByTestId(testID), 'focus');
  await fireEvent.changeText(screen.getByTestId(testID), query);
}

async function searchAndPick(testID: string, query: string, placeName: string) {
  await search(testID, query);
  await fireEvent.press(await screen.findByText(placeName, {}, { timeout: 3000 }));
}

async function chooseTime(period: string) {
  await fireEvent.press(screen.getByTestId('time-select'));
  await fireEvent.press(await screen.findByTestId(`time-option-${period}`));
}

describe('safety map screen', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('shows reported areas with their limitations rather than a bare map', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);

    // The caveats are one tap away, under the map.
    await fireEvent.press(await screen.findByTestId('about-map'));
    expect((await screen.findAllByText('About the map')).length).toBe(2);
    expect(screen.getByText(/Each circle marks a place with 3 or more reports in the last 30 days/)).toBeTruthy();
    // Nothing about how the data is processed.
    expect(screen.queryByText(/AI classifications|1 km|small number of reports|are not shown because/)).toBeNull();
    queryClient.clear();
  });

  it('plans a journey by searching for places and explains every route', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');

    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');

    await fireEvent.press(screen.getByText('Compare routes'));

    expect(await screen.findByText('Fastest route')).toBeTruthy();
    await waitFor(() => expect(screen.getAllByText('Another route').length).toBeGreaterThan(0));
    // Each route is explained, not only ranked.
    expect(screen.getAllByText(/Passes|min/).length).toBeGreaterThan(0);
    // The general disclaimer sits under "About this information", not under the routes.
    expect(screen.queryByText(/No route is guaranteed to be safe/)).toBeNull();
    await fireEvent.press(screen.getByTestId('about-map'));
    expect(await screen.findByText(/No route is guaranteed to be safe/)).toBeTruthy();
    // One general disclaimer, no separate box about nothing being reported.
    expect(screen.queryByText('No reported areas on these routes')).toBeNull();
    queryClient.clear();
  });

  it('matches places by area as well as by name', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');

    await search('planner-origin', 'Colombo 04');

    expect(await screen.findByText('Bambalapitiya Railway Station')).toBeTruthy();
    queryClient.clear();
  });

  it('says so plainly when nothing matches, and still offers the map', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');

    await search('planner-origin', 'zzzzzz');

    expect(await screen.findByText(/No matching place found/)).toBeTruthy();
    queryClient.clear();
  });

  it('never changes the journey when the map itself is tapped', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');

    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    const chosen = screen.getAllByDisplayValue('Majestic City');
    expect(chosen.length).toBeGreaterThan(0);

    // Tapping the map, including on a reported area, must leave the planned
    // journey alone: the two used to compete for the same gesture.
    await fireEvent(screen.getByTestId('safety-map'), 'press', {
      nativeEvent: { coordinate: { latitude: 6.9, longitude: 79.86 } },
    });

    expect(screen.getAllByDisplayValue('Majestic City').length).toBe(chosen.length);
    queryClient.clear();
  });

  it('explains a declined location permission without blocking the flow', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');

    // The option sits on the start field itself.
    await fireEvent.press(screen.getByLabelText('Use my location'));

    expect(await screen.findByText(/Location permission was declined/)).toBeTruthy();
    // Searching must still work after a denial.
    await searchAndPick('planner-origin', 'Fort', 'Colombo Fort Railway Station');
    expect(await screen.findByDisplayValue('Colombo Fort Railway Station')).toBeTruthy();
    queryClient.clear();
  });
});

describe('current location as the start', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('offers it on the start field only, and again while the field is focused', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    expect(screen.getAllByLabelText('Use my location')).toHaveLength(1);
    await fireEvent(screen.getByTestId('planner-destination'), 'focus');
    expect(screen.queryByText('Use my location')).toBeNull();
    await fireEvent(screen.getByTestId('planner-origin'), 'focus');
    await fireEvent.press(await screen.findByText('Use my location'));
    expect(await screen.findByText(/Location permission was declined/)).toBeTruthy();
    queryClient.clear();
  });
});

describe('privacy and sharing terms', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('are kept under "About this information"', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await fireEvent.press(await screen.findByTestId('about-map'));
    expect(await screen.findByText('Privacy and sharing')).toBeTruthy();
    expect(screen.getByText(/Your journey stays on your phone unless you share it/)).toBeTruthy();
    expect(screen.getByText(/The link ends when you stop sharing or end the journey/)).toBeTruthy();
    queryClient.clear();
  });
});

describe('nothing reported for the chosen time', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('says it once, in one line, and offers to show any time', async () => {
    const hotspots = testServices.safetyMap.getHotspots.bind(testServices.safetyMap);
    jest.spyOn(testServices.safetyMap, 'getHotspots').mockImplementation(async (request) => {
      const result = await hotspots(request);
      return request.timePeriod === 'all' ? result : { ...result, hotspots: [] };
    });
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    expect(await screen.findByText(/No reports for this time/)).toBeTruthy();
    await fireEvent.press(screen.getByText('Show any time'));
    await waitFor(() => { expect(screen.queryByTestId('empty-areas')).toBeNull(); });
    queryClient.clear();
  });
});

describe('place inputs', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('show a visible cursor although they have no underline', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    for (const id of ['planner-origin', 'planner-destination']) {
      expect(screen.getByTestId(id).props.selectionColor).toBe('#133148');
      expect(screen.getByTestId(id).props.cursorColor).toBe('#133148');
    }
    queryClient.clear();
  });
});

describe('route options', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('selects the quickest route when nothing is reported, wherever it is in the list', async () => {
    const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
    jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => {
      const result = await compare(request);
      // The first route is the slow one; nothing is reported on any of them.
      const routes = result.routes.map((route, index) => ({
        ...route, durationSeconds: index === 0 ? 3000 : 600 * index, hotspotsPassed: 0,
      }));
      return { ...result, recommendedRouteId: null, routes };
    });
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));

    const quickest = await screen.findByLabelText(/\. 10 min$/);
    await waitFor(() => { expect(quickest.props.accessibilityState.selected).toBe(true); });
    expect(screen.getByLabelText(/\. 50 min$/).props.accessibilityState.selected).toBe(false);
    // Cards run from the fastest to the slowest, whatever order they arrived in.
    const times = screen.getAllByLabelText(/\. \d+ min$/).map((card) =>
      Number(/(\d+) min$/.exec(card.props.accessibilityLabel)![1]));
    expect(times).toEqual([...times].sort((x, y) => x - y));
    expect(times[times.length - 1]).toBe(50);
    queryClient.clear();
    jest.restoreAllMocks();
  });

  it('chooses the route swiped to', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');
    const cards = () => screen.getAllByLabelText(
      /^(Fastest route|Another route|Fewer reported areas|Avoids all reported areas)\. \d+ min/);
    const chosen = () => cards().findIndex((card) => card.props.accessibilityState.selected);
    expect(cards().length).toBeGreaterThan(1);

    // The side with more cards fades; the other is left clear.
    const faded = (side: 'left' | 'right') =>
      screen.queryByTestId(`route-fade-${side}`, { includeHiddenElements: true }) !== null;
    expect([faded('left'), faded('right')]).toEqual([chosen() > 0, chosen() < cards().length - 1]);

    const target = chosen() === 0 ? cards().length - 1 : 0;
    // An offset past the end settles on the last card.
    await fireEvent(screen.getByTestId('route-carousel'), 'momentumScrollEnd',
      { nativeEvent: { contentOffset: { x: target === 0 ? 0 : 100_000 } } });
    await waitFor(() => { expect(chosen()).toBe(target); });
    expect([faded('left'), faded('right')]).toEqual([target > 0, target === 0]);
    queryClient.clear();
  });
});

describe('the keyboard', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('goes away when routes are compared', async () => {
    const dismiss = jest.spyOn(Keyboard, 'dismiss');
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    dismiss.mockClear();
    await fireEvent.press(screen.getByText('Compare routes'));
    expect(dismiss).toHaveBeenCalled();
    await screen.findByText('Fastest route');
    queryClient.clear();
    dismiss.mockRestore();
  });
});

describe('map notes', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('keeps the tap hint under the map and the blank-space caveat under "About"', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await chooseTime('all');
    expect(await screen.findByText(/Tap a marked area on the map/)).toBeTruthy();
    expect(screen.queryByText(/No circle doesn.t mean a place is safe/)).toBeNull();
    await fireEvent.press(screen.getByTestId('about-map'));
    expect(await screen.findByText(/No circle doesn.t mean a place is safe/)).toBeTruthy();
    queryClient.clear();
  });
});

describe('on-map labels', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('shows the report count on each reported area', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');

    // The count is readable on the map, not only after opening a card.
    expect(screen.getAllByText(/^\d+$/).length).toBeGreaterThan(0);
    queryClient.clear();
  });

  it('shows walking time on every route once they are compared', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');

    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');

    const durations = screen.getAllByText(/^\d+ min$/);
    expect(durations.length).toBeGreaterThanOrEqual(2);
    queryClient.clear();
  });
});

describe('travel mode', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('compares by car in less time than on foot over the same roads', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');

    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Fort', 'Colombo Fort Railway Station');

    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');
    const walking = screen.getAllByText(/^\d+ min$/).map((node) => node.props.children);

    // The planner stays after comparing: the mode can be changed at once.
    await fireEvent.press(screen.getByLabelText('Drive'));
    await fireEvent.press(screen.getByText('Compare routes'));
    await waitFor(() => {
      const driving = screen.getAllByText(/^\d+ min$/).map((node) => node.props.children);
      expect(driving).not.toEqual(walking);
    });
    queryClient.clear();
  });
});

describe('the planner once routes are compared', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('stays on screen with its places and buttons', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');

    expect(screen.getByTestId('planner-origin')).toBeTruthy();
    expect(screen.getByTestId('planner-destination')).toBeTruthy();
    expect(screen.getByTestId('extra-time-select')).toBeTruthy();
    expect(screen.getByTestId('time-select')).toBeTruthy();
    expect(screen.getByLabelText('Drive')).toBeTruthy();
    expect(screen.getByText('Compare routes')).toBeTruthy();
    queryClient.clear();
  });
});

describe('changing the time of day with routes on screen', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('compares once the filter rests, and reuses an answer it already has', async () => {
    const spy = jest.spyOn(testServices.safetyMap, 'compareRoutes');
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await chooseTime('all');
    // Changing the time before comparing asks for nothing.
    await new Promise((resolve) => { setTimeout(resolve, TIME_RECOMPARE_MS + 200); });
    expect(spy).not.toHaveBeenCalled();
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');
    // The hint about tapping makes way for the routes.
    expect(screen.queryByText(/Tap a marked area on the map/)).toBeNull();

    // Two quick taps: one comparison, for the last of them.
    await chooseTime('morning');
    await chooseTime('night');
    await waitFor(() => { expect(spy).toHaveBeenCalledTimes(2); }, { timeout: 3000 });
    expect(spy.mock.calls[1][0]).toMatchObject({ timePeriod: 'night', extraTime: 'default' });

    await chooseTime('all');
    await new Promise((resolve) => { setTimeout(resolve, TIME_RECOMPARE_MS + 200); });
    expect(spy).toHaveBeenCalledTimes(2);
    expect(screen.getByText('Fastest route')).toBeTruthy();
    queryClient.clear();
  });
});

describe('the extra time asked with the journey', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('is the usual one unless the traveller gives more', async () => {
    const spy = jest.spyOn(testServices.safetyMap, 'compareRoutes');
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    // Each button says its amount, with no names for them.
    for (const amount of ['+5–15 min', '+10–30 min', 'No limit']) expect(screen.getByText(amount)).toBeTruthy();
    expect(screen.queryByText(/^(Usual|More|Any)$/)).toBeNull();
    expect(screen.getByTestId('extra-time-option-default').props.accessibilityState.selected).toBe(true);

    await fireEvent.press(screen.getByTestId('extra-time-option-more'));
    expect(screen.getByTestId('extra-time-option-more').props.accessibilityState.selected).toBe(true);
    // Choosing alone asks for nothing.
    expect(spy).not.toHaveBeenCalled();

    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');
    expect(spy.mock.calls[0][0]).toMatchObject({ extraTime: 'more' });

    // A new time of day keeps what was asked for. The screen opens on the
    // current one, so pick another.
    const later = currentTimePeriod() === 'morning' ? 'evening' : 'morning';
    await chooseTime(later);
    await waitFor(() => { expect(spy).toHaveBeenCalledTimes(2); }, { timeout: 3000 });
    expect(spy.mock.calls[1][0]).toMatchObject({ timePeriod: later, extraTime: 'more' });

    // With routes on screen, another button compares them again at once.
    await fireEvent.press(screen.getByTestId('extra-time-option-any'));
    await waitFor(() => { expect(spy).toHaveBeenCalledTimes(3); });
    expect(spy.mock.calls[2][0]).toMatchObject({ timePeriod: later, extraTime: 'any' });
    queryClient.clear();
  });
});

describe('route cards', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('say each thing once', async () => {
    const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
    jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => {
      const result = await compare(request);
      const [first] = result.routes;
      const clear = { ...first, id: 'route-9', role: 'avoids-all' as const, hotspotsPassed: 0,
        incidentCategories: [], safetyConcerns: [], durationSeconds: first.durationSeconds + 60 };
      const exposed = { ...first, hotspotsPassed: 1, incidentCategories: ['stalking' as const],
        safetyConcerns: ['poor_lighting' as const] };
      return { ...result, routes: [exposed, clear], clearRouteId: clear.id, recommendedRouteId: clear.id };
    });
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    await fireEvent.press(screen.getByText('Compare routes'));

    expect(await screen.findByText('Avoids all reported areas')).toBeTruthy();
    expect(screen.getByText('Passes 1 reported area')).toBeTruthy();
    // Each kind of report is named on its own, never joined into one cut-off line.
    const tray = screen.getByTestId('route-tray');
    expect(tray).toBeTruthy();
    expect(screen.queryByText(/ · .* · /)).toBeNull();
    // Nothing reported on a route is stated plainly, never as good news.
    expect(screen.getByText('No reports on it')).toBeTruthy();
    expect(screen.queryByText(/Passes no reported areas|No reported issues|Avoids everything|enters no reported/))
      .toBeNull();
    queryClient.clear();
    jest.restoreAllMocks();
  });
});

describe('routes with nothing reported on them', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('say so on their cards, without a separate warning', async () => {
    const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
    jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => {
      const result = await compare(request);
      return { ...result, hotspotDataAvailable: true,
        routes: result.routes.map((route) => ({ ...route, hotspotsPassed: 0 })) };
    });
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    await fireEvent.press(screen.getByText('Compare routes'));
    expect((await screen.findAllByText('No reports on it')).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Not enough data|not enough reports/i)).toBeNull();
    queryClient.clear();
  });
});

describe('about the map', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('pops up from the button at the end, in three parts, and closes again', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    expect(screen.queryByText('Privacy and sharing')).toBeNull();
    // No count badge crowds the map.
    expect(screen.queryByText(/\d+ reported areas?$/)).toBeNull();

    await fireEvent.press(screen.getByTestId('about-map'));
    expect((await screen.findAllByText('About the map')).length).toBe(2); // the button and the sheet's title
    for (const heading of ['Reported areas', 'Routes', 'Privacy and sharing']) {
      expect(await screen.findByText(heading)).toBeTruthy();
    }
    await fireEvent.press(screen.getByLabelText('Close'));
    await waitFor(() => expect(screen.queryByText('Privacy and sharing')).toBeNull());

    // A tap outside closes it too.
    await fireEvent.press(screen.getByTestId('about-map'));
    await fireEvent.press(await screen.findByTestId('about-backdrop', { includeHiddenElements: true }));
    await waitFor(() => expect(screen.queryByText('Privacy and sharing')).toBeNull());
    queryClient.clear();
  });

  it('no longer offers a language switch on the map tab', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    expect(screen.queryByText('සිංහල')).toBeNull();
    queryClient.clear();
  });
});

describe('changing the places', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('shows no second copy of them floating over the screen', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    await fireEvent(screen.getByTestId('screen-scroll'), 'scroll', { nativeEvent: { contentOffset: { y: 900 } } });
    expect(screen.queryByTestId('floating-trip')).toBeNull();
    queryClient.clear();
  });

  it('drops routes compared for places that have since changed', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');

    await fireEvent.press(screen.getByLabelText('Swap'));
    await waitFor(() => { expect(screen.queryByText('Fastest route')).toBeNull(); });
    queryClient.clear();
  });
});

describe('journey steps on the road', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('marks each stop of the journey as the traveller reaches it', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    expect(screen.getByLabelText('1. Plan, next step')).toBeTruthy();

    await searchAndPick('planner-origin', 'Bamba', 'Bambalapitiya Railway Station');
    await searchAndPick('planner-destination', 'Majestic', 'Majestic City');
    expect(screen.getByLabelText('1. Plan, done')).toBeTruthy();
    expect(screen.getByLabelText('2. Compare, next step')).toBeTruthy();

    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');
    expect(screen.getByLabelText('2. Compare, done')).toBeTruthy();
    expect(screen.getByLabelText('3. Travel, next step')).toBeTruthy();
    expect(screen.getByLabelText('4. Share')).toBeTruthy();
    queryClient.clear();
  });
});
