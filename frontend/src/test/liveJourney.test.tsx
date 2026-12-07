import { act, fireEvent, screen, waitFor, within } from '@testing-library/react-native';
import { Linking, Share, Vibration } from 'react-native';

import { SafetyMapScreen } from '../features/safety';
import { APPROACH_BUZZ, ENTER_BUZZ } from '../features/safety/hooks/useApproachWarnings';
import { ARRIVAL_REMINDER_MS, ARRIVAL_TIMEOUT_MS } from '../features/safety/hooks/useLiveJourney';
import i18n from '../i18n';
import { ApiError } from '../services/api/ApiError';
import type { RouteAdvice, ShareSession } from '../services/contracts';
import { placeSuggestionSchema } from '../services/contracts/places';
import { routeAdviceSchema, routeComparisonResultSchema } from '../services/contracts/safetyMap';
import { demoHotspots } from '../services/mocks/fixtures/safetyMap';
import { testServices } from './fakes/services';
import { renderWithProviders } from './renderWithProviders';

type Fix = { coords: { latitude: number; longitude: number; accuracy: number } };
const Location = jest.requireMock('expo-location') as {
  requestForegroundPermissionsAsync: jest.Mock;
  watchPositionAsync: jest.Mock;
};

let emit: ((fix: Fix) => void) | null = null;
const remove = jest.fn();

function grantLocation() {
  Location.requestForegroundPermissionsAsync.mockResolvedValue({ granted: true });
  Location.watchPositionAsync.mockImplementation(async (_options: unknown, callback: (fix: Fix) => void) => {
    emit = callback;
    return { remove };
  });
}

async function at(latitude: number, longitude: number) {
  await act(async () => { emit?.({ coords: { latitude, longitude, accuracy: 15 } }); });
}

// The destination the journeys below are planned to.
const FORT = [6.9335, 79.8507] as const;

async function pick(testID: string, query: string, name: string) {
  await fireEvent(screen.getByTestId(testID), 'focus');
  await fireEvent.changeText(screen.getByTestId(testID), query);
  await fireEvent.press(await screen.findByText(name, {}, { timeout: 3000 }));
}

// The map defaults to the current time of day; tests must not depend on the clock.
async function chooseTime(period: string) {
  await fireEvent.press(screen.getByTestId('time-select'));
  await fireEvent.press(await screen.findByTestId(`time-option-${period}`));
}

async function anyTime() {
  await chooseTime('all');
}

async function planAndStart() {
  const rendered = await renderWithProviders(<SafetyMapScreen />);
  await screen.findByTestId('about-map');
  await anyTime();
  await pick('planner-origin', 'Kollupitiya Railway', 'Kollupitiya Railway Station');
  await pick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
  await fireEvent.press(screen.getByText('Compare routes'));
  await screen.findByText('Fastest route');
  await fireEvent.press(screen.getByText('Start journey'));
  await screen.findByTestId('journey-live-card');
  return rendered;
}

// The arrival buzz is a plain one; areas coming up or entered buzz in a pattern.
// The destination below lies inside the Fort demo area, so both happen there.
const arrivalBuzzes = (buzz: jest.SpyInstance) => buzz.mock.calls.filter((call) => call.length === 0).length;

const share: ShareSession = {
  id: 'share-1', journeyId: 'j', trackingUrl: 'https://track.example.invalid/t/fictional-token',
  expiresAt: new Date(Date.now() + 30 * 60_000).toISOString(),
};

describe('live journey', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en');
    emit = null;
    grantLocation();
  });
  afterEach(() => { jest.restoreAllMocks(); Location.requestForegroundPermissionsAsync.mockResolvedValue({ granted: false }); });

  it('follows the traveller with a moving dot and time left, then ends', async () => {
    const { queryClient } = await planAndStart();
    expect(screen.getByText('Finding you…')).toBeTruthy();
    // Every few steps, so the dot visibly moves on foot.
    expect(Location.watchPositionAsync).toHaveBeenLastCalledWith(
      expect.objectContaining({ distanceInterval: 3 }), expect.any(Function));

    // The routes make way for the live card, which says which one is followed.
    expect(screen.queryByTestId('route-tray')).toBeNull();
    expect(screen.getByTestId('followed-route').props.children).toMatch(/route/i);

    // They are a drag (or a tap on the handle) away, with the followed one marked.
    expect(screen.getByText('Show route options')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('route-handle'));
    expect(screen.getByText('Hide route options')).toBeTruthy();
    expect(screen.getByTestId('route-tray')).toBeTruthy();
    expect(screen.getByText('Following')).toBeTruthy();
    expect(screen.getByLabelText('Hide route options')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('route-handle'));
    expect(screen.queryByTestId('route-tray')).toBeNull();

    await at(6.915, 79.849);
    expect(screen.getByTestId('live-position').props.coordinate).toEqual({ latitude: 6.915, longitude: 79.849 });
    // Time and distance left read as one line.
    expect(screen.getByText(/^\d+ min · \d+\.\d km to go$/)).toBeTruthy();
    expect(screen.getByText(/^Arrive ~/)).toBeTruthy();
    const along = () => screen.getByTestId('journey-track').props.accessibilityValue.now;
    const earlier = along();
    await at(6.92, 79.8495);
    expect(screen.getByTestId('live-position').props.coordinate).toEqual({ latitude: 6.92, longitude: 79.8495 });
    // The traveller moves along the little road.
    expect(along()).toBeGreaterThan(earlier);

    // Close to the destination it reads in metres.
    await at(6.928, 79.85);
    expect(screen.getByText(/^\d+ min · \d{1,3} m to go$/)).toBeTruthy();

    await fireEvent.press(screen.getByText('End journey'));
    await waitFor(() => expect(screen.queryByTestId('live-position')).toBeNull());
    expect(remove).toHaveBeenCalled();
    expect(screen.getByText('Start journey')).toBeTruthy();
    queryClient.clear();
  });

  it('says when the traveller is inside a reported area, without calling it a warning about now', async () => {
    const { queryClient } = await planAndStart();
    const fort = demoHotspots.hotspots.find((hotspot) => hotspot.areaName === 'Fort, Colombo')!;
    await at(fort.center.latitude, fort.center.longitude);
    expect(screen.getByText('You are in a reported area')).toBeTruthy();
    expect(screen.getByText(/around Fort, Colombo\. This is not a warning about now/)).toBeTruthy();
    queryClient.clear();
  });

  it('warns before a reported area on the route, once, and again on entering it', async () => {
    const buzz = jest.spyOn(Vibration, 'vibrate').mockImplementation(() => undefined);
    buzz.mockClear();
    const { queryClient } = await planAndStart();
    await at(6.92, 79.8495);
    expect(screen.queryByTestId('approach-warning')).toBeNull();
    expect(buzz).not.toHaveBeenCalled();

    // About 230 m short of the Fort area's edge: told now, while there is a choice.
    await at(6.928, 79.85);
    const warning = screen.getByTestId('approach-warning');
    expect(within(warning).getByText(/^Reported area ahead · about \d+ m$/)).toBeTruthy();
    expect(within(warning).getByText(
      'Incidents have been reported around Fort, Colombo, ahead of you. This does not mean something will happen.',
    )).toBeTruthy();
    expect(within(warning).getByText('Find another way')).toBeTruthy();
    expect(within(warning).getByText('Share my trip')).toBeTruthy();
    expect(buzz).toHaveBeenCalledTimes(1);
    expect(buzz).toHaveBeenLastCalledWith(APPROACH_BUZZ);
    expect(screen.queryByText('You are in a reported area')).toBeNull();

    // Moving on does not buzz again; "OK" puts it away until the area is behind her.
    await at(6.9285, 79.85);
    expect(buzz).toHaveBeenCalledTimes(1);
    await fireEvent.press(within(warning).getByText('OK'));
    expect(screen.queryByTestId('approach-warning')).toBeNull();
    await at(6.929, 79.85);
    expect(screen.queryByTestId('approach-warning')).toBeNull();

    // Entering is its own, longer buzz.
    const fort = demoHotspots.hotspots.find((hotspot) => hotspot.areaName === 'Fort, Colombo')!;
    await at(fort.center.latitude, fort.center.longitude);
    expect(screen.getByText('You are in a reported area')).toBeTruthy();
    expect(buzz).toHaveBeenCalledTimes(2);
    expect(buzz).toHaveBeenLastCalledWith(ENTER_BUZZ);
    queryClient.clear();
  });

  it('does not warn from a rough position fix', async () => {
    const buzz = jest.spyOn(Vibration, 'vibrate').mockImplementation(() => undefined);
    buzz.mockClear();
    const { queryClient } = await planAndStart();
    await act(async () => { emit?.({ coords: { latitude: 6.928, longitude: 79.85, accuracy: 150 } }); });
    expect(screen.queryByTestId('approach-warning')).toBeNull();
    expect(buzz).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('plans again from where the traveller is when she asks for another way', async () => {
    const compare = jest.spyOn(testServices.safetyMap, 'compareRoutes');
    const { queryClient } = await planAndStart();
    compare.mockClear();
    await at(6.928, 79.85);
    await fireEvent.press(within(screen.getByTestId('approach-warning')).getByText('Find another way'));
    await waitFor(() => expect(screen.queryByTestId('journey-live-card')).toBeNull());
    await waitFor(() => expect(compare).toHaveBeenCalled());
    expect(compare.mock.calls.at(-1)?.[0]).toMatchObject({
      origin: { latitude: 6.928, longitude: 79.85 }, destination: { latitude: FORT[0], longitude: FORT[1] },
    });
    expect(await screen.findByText('Start journey')).toBeTruthy();
    queryClient.clear();
  });

  it('watches around the traveller with no plan, warning about areas in the direction she moves', async () => {
    const buzz = jest.spyOn(Vibration, 'vibrate').mockImplementation(() => undefined);
    buzz.mockClear();
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await anyTime();
    await fireEvent.press(screen.getByText('Watch around me'));
    expect(await screen.findByText('Watching around you')).toBeTruthy();
    // Nothing to arrive at and nothing to share: no route, no link.
    expect(screen.queryByTestId('journey-track')).toBeNull();
    expect(screen.queryByText(/Send link to|Share my journey link/)).toBeNull();

    // Walking north, towards the Fort area.
    await at(6.925, 79.85);
    expect(screen.queryByTestId('approach-warning')).toBeNull();
    await at(6.928, 79.85);
    const warning = screen.getByTestId('approach-warning');
    expect(within(warning).getByText(/^Reported area ahead · about \d+ m$/)).toBeTruthy();
    expect(within(warning).queryByText('Find another way')).toBeNull();
    expect(within(warning).queryByText('Share my trip')).toBeNull();
    expect(buzz).toHaveBeenLastCalledWith(APPROACH_BUZZ);

    await fireEvent.press(screen.getByText('Stop watching'));
    await waitFor(() => expect(screen.queryByTestId('journey-live-card')).toBeNull());
    expect(screen.getByText('Watch around me')).toBeTruthy();
    queryClient.clear();
  });

  it('does not warn about an area she is walking away from', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await anyTime();
    await fireEvent.press(screen.getByText('Watch around me'));
    await screen.findByText('Watching around you');
    // About 120 m, then 230 m, from the Fort area's edge, but heading south, away from it.
    await at(6.929, 79.85);
    await at(6.928, 79.85);
    expect(screen.queryByTestId('approach-warning')).toBeNull();
    queryClient.clear();
  });

  it('keeps the position on the phone until sharing starts, then sends it to the backend', async () => {
    // The server answers that sharing is live (the offline mock cannot share).
    const update = jest.spyOn(testServices.journeys, 'updateLocation').mockImplementation(async (id) => ({
      id, status: 'active', startedAt: '', expiresAt: '', sharing: true, shareExpiresAt: share.expiresAt,
    }));
    jest.spyOn(testServices.journeys, 'share').mockResolvedValue(share);
    const sms = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    const save = jest.spyOn(testServices.journeys, 'start');
    const { queryClient } = await planAndStart();

    await at(6.915, 79.849);
    // Following alone saves and sends nothing.
    expect(save).not.toHaveBeenCalled();
    expect(update).not.toHaveBeenCalled();

    await fireEvent.press(screen.getByText('Send link to Amma'));
    await screen.findByTestId('sharing-on');
    expect(save).toHaveBeenCalledTimes(1);
    // One tap: the SMS draft opens to her emergency contact with the tokenised link.
    expect(sms).toHaveBeenCalledWith(expect.stringMatching(/^sms:\+94771234567[?&]body=/));
    expect(decodeURIComponent(sms.mock.calls[0][0])).toContain(share.trackingUrl);
    // The contact sees a dot straight away.
    await waitFor(() => expect(update).toHaveBeenCalledWith(expect.any(String),
      { latitude: 6.915, longitude: 79.849 }, 15, expect.objectContaining({ userId: expect.any(String) }), true));
    expect(screen.getByText('Sharing is on')).toBeTruthy();
    // Shown only once the server has actually taken a position.
    expect(await screen.findByText(/^Position sent /)).toBeTruthy();
    expect(screen.getByText(/^Until .* · keep SafeStep open$/)).toBeTruthy();
    queryClient.clear();
  });

  it('stops sharing on request without ending the journey', async () => {
    jest.spyOn(testServices.journeys, 'share').mockResolvedValue(share);
    const stopSharing = jest.spyOn(testServices.journeys, 'stopSharing');
    jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    const shareSheet = jest.spyOn(Share, 'share').mockResolvedValue({ action: 'sharedAction', activityType: undefined });
    const { queryClient } = await planAndStart();

    await fireEvent.press(screen.getByText('Send link to Amma'));
    await screen.findByTestId('sharing-on');
    await fireEvent.press(screen.getByLabelText('Share another way'));
    expect(shareSheet.mock.calls[0][0].message).toContain(share.trackingUrl);

    await fireEvent.press(screen.getByText('Stop sharing'));
    await waitFor(() => expect(screen.queryByTestId('sharing-on')).toBeNull());
    expect(stopSharing).toHaveBeenCalledWith('share-1', expect.anything());
    expect(screen.getByTestId('journey-live-card')).toBeTruthy();
    queryClient.clear();
  });

  it('with no emergency contact, opens the share sheet and says nobody was sent it', async () => {
    jest.spyOn(testServices.contacts, 'list').mockResolvedValue([]);
    jest.spyOn(testServices.journeys, 'share').mockResolvedValue(share);
    const sms = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    const shareSheet = jest.spyOn(Share, 'share').mockResolvedValue({ action: 'dismissedAction', activityType: undefined });
    const { queryClient } = await planAndStart();
    sms.mockClear();

    expect(screen.queryByLabelText('Share another way')).toBeNull();
    await fireEvent.press(await screen.findByText('Share my journey link'));
    await screen.findByTestId('sharing-on');
    await waitFor(() => { expect(shareSheet).toHaveBeenCalledTimes(1); });
    expect(shareSheet.mock.calls[0][0].message).toContain(share.trackingUrl);
    expect(sms).not.toHaveBeenCalled();
    // Dismissed or not, the app cannot know the link went, so it keeps saying so.
    expect(screen.getByText(/no emergency contact to send this to/)).toBeTruthy();
    expect(screen.getByText('Share link')).toBeTruthy();
    queryClient.clear();
  });

  it('can start sharing straight into another app', async () => {
    const create = jest.spyOn(testServices.journeys, 'share').mockResolvedValue(share);
    const sms = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    const shareSheet = jest.spyOn(Share, 'share').mockResolvedValue({ action: 'sharedAction', activityType: undefined });
    const { queryClient } = await planAndStart();
    // Forget anything opened by earlier journeys in this file.
    sms.mockClear();

    await fireEvent.press(screen.getByLabelText('Share another way'));
    await screen.findByTestId('sharing-on');
    await waitFor(() => { expect(shareSheet).toHaveBeenCalledTimes(1); });
    expect(shareSheet.mock.calls[0][0].message).toContain(share.trackingUrl);
    expect(create).toHaveBeenCalledTimes(1);
    // Only the chosen way is opened.
    expect(sms).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('explains that sharing needs the server in offline demo mode', async () => {
    const { queryClient } = await planAndStart();
    await fireEvent.press(screen.getByText('Send link to Amma'));
    expect(await screen.findByText(/Sharing needs a connection to the SafeStep server/)).toBeTruthy();
    queryClient.clear();
  });

  it('does not start when location is declined', async () => {
    Location.requestForegroundPermissionsAsync.mockResolvedValue({ granted: false });
    const start = jest.spyOn(testServices.journeys, 'start');
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await pick('planner-origin', 'Kollupitiya Railway', 'Kollupitiya Railway Station');
    await pick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');
    await fireEvent.press(screen.getByText('Start journey'));
    expect(await screen.findByText(/so the journey cannot follow you/)).toBeTruthy();
    expect(start).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('starts without the server, says when sharing fails, and leaves nothing saved', async () => {
    jest.spyOn(testServices.journeys, 'share').mockRejectedValue(new ApiError('network', 'offline'));
    const remove_ = jest.spyOn(testServices.journeys, 'stop');
    const { queryClient } = await planAndStart();
    await fireEvent.press(screen.getByText('Send link to Amma'));
    expect(await screen.findByText(/The journey could not be shared/)).toBeTruthy();
    // The journey saved for the link is removed again.
    await waitFor(() => expect(remove_).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId('journey-live-card')).toBeTruthy();
    queryClient.clear();
  });

  // A shared journey whose server says whatever the test sets.
  async function shareJourney(status: 'active' | 'arrived' = 'arrived') {
    jest.spyOn(testServices.journeys, 'share').mockResolvedValue(share);
    jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    const update = jest.spyOn(testServices.journeys, 'updateLocation').mockImplementation(async (id) => ({
      id, status, startedAt: '', expiresAt: '', sharing: true, shareExpiresAt: share.expiresAt,
    }));
    const rendered = await planAndStart();
    await fireEvent.press(screen.getByText('Send link to Amma'));
    await screen.findByTestId('sharing-on');
    return { ...rendered, update };
  }

  it('asks on arrival instead of ending the share, then confirms to the contact', async () => {
    const until = new Date(Date.now() + 30 * 60_000).toISOString();
    const confirm = jest.spyOn(testServices.journeys, 'confirmArrival').mockImplementation(async (id) => ({
      id, status: 'stopped', startedAt: '', expiresAt: '', sharing: false, shareExpiresAt: until,
    }));
    const buzz = jest.spyOn(Vibration, 'vibrate').mockImplementation(() => undefined);
    buzz.mockClear();
    const deleted = jest.spyOn(testServices.journeys, 'stop');
    const { queryClient, update } = await shareJourney();

    await at(...FORT);
    expect(await screen.findByText("You've arrived. Stop sharing?")).toBeTruthy();
    expect(arrivalBuzzes(buzz)).toBe(1);
    expect(screen.getByTestId('sharing-on')).toBeTruthy(); // still shared until answered
    expect(confirm).not.toHaveBeenCalled();

    await fireEvent.press(screen.getByText("Yes, I've arrived"));
    expect(await screen.findByText(/Your contact can see that you confirmed arrival until/)).toBeTruthy();
    expect(confirm).toHaveBeenCalledWith(expect.any(String), true, expect.anything());
    expect(screen.queryByTestId('sharing-on')).toBeNull();
    const sent = update.mock.calls.length;
    await at(6.9336, 79.8508);
    expect(update).toHaveBeenCalledTimes(sent); // nothing more leaves the phone
    // Ending now keeps the short "arrived" notice for the contact.
    await fireEvent.press(screen.getByText('End journey'));
    await waitFor(() => expect(screen.queryByTestId('journey-live-card')).toBeNull());
    expect(deleted).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('keeps sharing when asked to, and does not ask again', async () => {
    const confirm = jest.spyOn(testServices.journeys, 'confirmArrival').mockImplementation(async (id) => ({
      id, status: 'active', startedAt: '', expiresAt: '', sharing: true, shareExpiresAt: share.expiresAt,
    }));
    const { queryClient, update } = await shareJourney();
    await at(...FORT);
    await fireEvent.press(await screen.findByText('Keep sharing'));
    await waitFor(() => expect(screen.queryByTestId('arrival-prompt')).toBeNull());
    expect(confirm).toHaveBeenCalledWith(expect.any(String), false, expect.anything());
    expect(screen.getByTestId('sharing-on')).toBeTruthy();

    // Later positions tell the server not to look for an arrival.
    const now = Date.now();
    jest.spyOn(Date, 'now').mockReturnValue(now + 11_000);
    await at(...FORT);
    expect(update.mock.calls.at(-1)?.[4]).toBe(false);
    expect(screen.queryByTestId('arrival-prompt')).toBeNull();
    queryClient.clear();
  });

  it('reminds after three minutes and stops sharing after an hour, claiming nothing', async () => {
    const buzz = jest.spyOn(Vibration, 'vibrate').mockImplementation(() => undefined);
    buzz.mockClear();
    const stopSharing = jest.spyOn(testServices.journeys, 'stopSharing');
    const confirm = jest.spyOn(testServices.journeys, 'confirmArrival');
    const { queryClient } = await shareJourney();
    // Only while arriving: the testing library mistakes a spied timer for a fake one.
    const timeout = jest.spyOn(global, 'setTimeout');
    await at(...FORT);
    const scheduled = [...timeout.mock.calls];
    timeout.mockRestore();
    await screen.findByTestId('arrival-prompt');
    const fire = async (delay: number) => {
      const callback = scheduled.find((call) => call[1] === delay)?.[0] as () => void;
      await act(async () => { callback(); });
    };

    await fire(ARRIVAL_REMINDER_MS);
    expect(arrivalBuzzes(buzz)).toBe(2);
    await fire(ARRIVAL_TIMEOUT_MS);
    expect(screen.getByText('Sharing ended because arrival was not confirmed.')).toBeTruthy();
    expect(screen.queryByTestId('sharing-on')).toBeNull();
    expect(stopSharing).toHaveBeenCalledWith('share-1', expect.anything());
    expect(confirm).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('only offers to end the journey on arrival when nothing is shared', async () => {
    const confirm = jest.spyOn(testServices.journeys, 'confirmArrival');
    const { queryClient } = await planAndStart();
    await at(...FORT);
    expect(screen.getByTestId('arrival-prompt')).toBeTruthy();
    expect(screen.queryByText('Keep sharing')).toBeNull();
    await fireEvent.press(screen.getAllByText('End journey').at(-1)!);
    await waitFor(() => expect(screen.queryByTestId('journey-live-card')).toBeNull());
    expect(confirm).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('does not pretend the link is off when stopping cannot reach the server', async () => {
    const deleted = jest.spyOn(testServices.journeys, 'stop').mockRejectedValueOnce(new ApiError('network', 'offline'));
    const { queryClient } = await shareJourney('active');
    await fireEvent.press(screen.getByText('End journey'));
    expect(await screen.findByText(/your contact's link is still on/)).toBeTruthy();
    expect(screen.getByTestId('sharing-on')).toBeTruthy();
    // The next try gets through.
    await fireEvent.press(screen.getByText('End journey'));
    await waitFor(() => expect(screen.queryByTestId('journey-live-card')).toBeNull());
    expect(deleted).toHaveBeenCalledTimes(2);
    queryClient.clear();
  });

  it('brings a shared journey back after the app was closed, to resume or stop', async () => {
    const first = await shareJourney('active');
    await first.unmount();
    first.queryClient.clear();

    const again = await renderWithProviders(<SafetyMapScreen />, { signedIn: false });
    expect(await screen.findByTestId('journey-interrupted')).toBeTruthy();
    expect(screen.getByText(/Colombo Fort Railway Station was interrupted/)).toBeTruthy();
    expect(screen.getByText(/but no new positions are being sent/)).toBeTruthy();

    await fireEvent.press(screen.getByText('Resume journey'));
    await screen.findByTestId('sharing-on');
    first.update.mockClear();
    await at(6.915, 79.849);
    await waitFor(() => expect(first.update).toHaveBeenCalled());

    await fireEvent.press(screen.getByText('End journey'));
    await waitFor(() => expect(screen.queryByTestId('journey-live-card')).toBeNull());
    await again.unmount();
    again.queryClient.clear();
    // Ended journeys are forgotten.
    const last = await renderWithProviders(<SafetyMapScreen />, { signedIn: false });
    await screen.findByTestId('about-map');
    expect(screen.queryByTestId('journey-interrupted')).toBeNull();
    last.queryClient.clear();
  });

  it('can end an interrupted journey without resuming it', async () => {
    const deleted = jest.spyOn(testServices.journeys, 'stop');
    const first = await shareJourney('active');
    await first.unmount();
    first.queryClient.clear();

    const again = await renderWithProviders(<SafetyMapScreen />, { signedIn: false });
    await screen.findByTestId('journey-interrupted');
    await fireEvent.press(screen.getByText('End journey'));
    await waitFor(() => expect(screen.queryByTestId('journey-interrupted')).toBeNull());
    expect(deleted).toHaveBeenCalledTimes(1);
    again.queryClient.clear();
  });
});

describe('route reasoning and AI advice', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('labels AI advice as an estimate', async () => {
    jest.spyOn(testServices.safetyMap, 'getRouteAdvice').mockResolvedValue({
      caseId: 'c', status: 'ready', source: 'route_risk_agent', language: 'en', evidenceQuality: 'limited', recommendedRouteId: null, pickedBy: 'ai',
      fallbackReason: null, advice: 'Route 2 has the lowest reported exposure for 3 more minutes.',
    });
    const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
    jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => ({
      ...(await compare(request)), advice: { caseId: 'c', status: 'pending' as const },
    }));
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await pick('planner-origin', 'Kollupitiya Railway', 'Kollupitiya Railway Station');
    await pick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));

    expect(await screen.findByText('Route 2 has the lowest reported exposure for 3 more minutes.')).toBeTruthy();
    // One sentence is a point, not a headline with nothing under it.
    expect(screen.getAllByTestId('advice-point')).toHaveLength(1);
    expect(screen.queryByTestId('advice-headline')).toBeNull();
    expect(screen.getByText('AI estimate')).toBeTruthy();
    // That advice is checked is said once, in "About the map", not on every card.
    expect(screen.queryByText(/integrity agent|checked before/)).toBeNull();
    await fireEvent.press(screen.getByTestId('about-map'));
    expect(await screen.findByText(/AI route advice is checked before/)).toBeTruthy();
    // Estimate is said once: no stamp repeating it.
    expect(screen.queryByText(/not a verdict/)).toBeNull();
    // The fixed "why" section is gone; drawn demo lines are still said plainly.
    expect(screen.queryByText('Why these routes')).toBeNull();
    expect(screen.getByText(/These paths are approximate/)).toBeTruthy();
    queryClient.clear();
    jest.restoreAllMocks();
  });

});

describe('the advice and the traveller\'s own choice', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  async function compareWith(advice: 'ready' | 'unavailable') {
    const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
    const spy = jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => {
      const result = await compare(request);
      const [first] = result.routes;
      const quick = { ...first, id: 'route-1', durationSeconds: 1200, areaDistanceMeters: 4400, hotspotsPassed: 1 };
      const other = { ...first, id: 'route-2', role: 'alternative' as const, durationSeconds: 1380,
        areaDistanceMeters: 2000, hotspotsPassed: 1 };
      return { ...result, routes: [quick, other], recommendedRouteId: null,
        advice: { caseId: 'x', status: 'pending' as const } };
    });
    jest.spyOn(testServices.safetyMap, 'getRouteAdvice').mockResolvedValue({
      caseId: 'x', status: advice, source: advice === 'ready' ? 'route_risk_agent' : null, language: 'en',
      evidenceQuality: 'limited', recommendedRouteId: advice === 'ready' ? 'route-2' : null,
      pickedBy: advice === 'ready' ? 'ai' : null, fallbackReason: null,
      advice: advice === 'ready' ? 'This route has the lowest reported exposure.' : null,
    });
    const rendered = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await pick('planner-origin', 'Kollupitiya Railway', 'Kollupitiya Railway Station');
    await pick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));
    return { ...rendered, spy };
  }

  it('shows the suggestion\'s figures as tags, and what another choice would change', async () => {
    const { queryClient } = await compareWith('ready');
    expect(await screen.findByText('2.4 km less in reported areas than the quickest')).toBeTruthy();
    expect(screen.getByText('3 min longer than the quickest')).toBeTruthy();
    // The suggested route is selected: there is nothing to compare.
    await waitFor(() => { expect(screen.queryByTestId('route-difference')).toBeNull(); });
    expect(screen.getByText('About Route 2, the suggested route')).toBeTruthy();
    expect(screen.queryByText(/You're viewing/)).toBeNull();
    await fireEvent.press(screen.getByLabelText('Fastest route. 20 min'));
    expect(screen.getByText('3 min quicker · 2.4 km more in reported areas · same number of reported areas')).toBeTruthy();
    // The advice says it is not about the route now selected, and leads back.
    expect(screen.getByText("You're viewing Route 1. This advice is not about it.")).toBeTruthy();
    await fireEvent.press(screen.getByText('Show Route 2'));
    await waitFor(() => { expect(screen.queryByText(/You're viewing/)).toBeNull(); });
    await fireEvent.press(screen.getByLabelText('Fastest route. 20 min'));
    // Both pass one area, so the cards say what tells them apart.
    expect(screen.getByLabelText('Less in reported areas. 23 min')).toBeTruthy();
    expect(screen.getByText('4.4 km in reported areas')).toBeTruthy();
    expect(screen.getByText('2.0 km in reported areas')).toBeTruthy();
    queryClient.clear();
  });

  it('offers to try again when there is no advice', async () => {
    const { queryClient, spy } = await compareWith('unavailable');
    await fireEvent.press(await screen.findByText('Try again'));
    await waitFor(() => { expect(spy).toHaveBeenCalledTimes(2); });
    queryClient.clear();
  });
});

describe('extra time', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('says what a longer route would gain, shows it on request and goes back without asking again', async () => {
    const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
    const spy = jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => {
      const result = await compare(request);
      const extraTime = request.extraTime ?? 'default';
      // Asked for, the longer route is among those shown.
      const routes = extraTime === 'any'
        ? result.routes.map((route, index) => (index === result.routes.length - 1
          ? { ...route, extraDurationSeconds: 24 * 60 } : route))
        : result.routes;
      return { ...result, routes, extraTime, extraTimeLimits: { default: 9, more: 18 },
        hiddenRoute: extraTime === 'any' ? null : { extraMinutes: 24, extraTime: 'any' as const } };
    });
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await pick('planner-origin', 'Kollupitiya Railway', 'Kollupitiya Railway Station');
    await pick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText('Fastest route');
    expect(spy.mock.calls[0][0]).toMatchObject({ extraTime: 'default', language: 'en' });
    expect(screen.queryByTestId('longer-routes')).toBeNull();
    expect(screen.getByLabelText('A route passing fewer reported areas takes 24 min longer.')).toBeTruthy();
    expect(screen.getByText('+24 min')).toBeTruthy();

    await fireEvent.press(screen.getByTestId('hidden-route'));
    await waitFor(() => { expect(screen.queryByTestId('hidden-route')).toBeNull(); });
    expect(spy.mock.calls[1][0]).toMatchObject({ extraTime: 'any' });

    await fireEvent.press(screen.getByTestId('longer-routes'));
    expect(await screen.findByTestId('hidden-route')).toBeTruthy();
    expect(screen.queryByTestId('longer-routes')).toBeNull();
    // Both answers are remembered: no further request, so no further AI call.
    await fireEvent.press(screen.getByTestId('hidden-route'));
    await screen.findByTestId('longer-routes');
    expect(spy).toHaveBeenCalledTimes(2);
    queryClient.clear();
  });
});

describe('a reported area on the map', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('opens its card on the map, with what was reported and no technical detail', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await anyTime();
    await fireEvent.press(await screen.findByLabelText(/^5 reports/));
    expect(await screen.findByTestId('area-card')).toBeTruthy();
    expect(screen.getByText(/Most recent report/)).toBeTruthy();
    expect(screen.queryByText(/analysed|AI|small number of reports|This area is approximate/)).toBeNull();
    // The list of areas under the map is gone.
    expect(screen.queryByText('Reported areas')).toBeNull();
    // Demo data is labelled as such, never passed off as real reports: a badge
    // on the map, and the full sentence under "About this information".
    expect(screen.getByText('Demo data')).toBeTruthy();
    await fireEvent.press(screen.getByLabelText('Close area details'));
    expect(screen.queryByTestId('area-card')).toBeNull();
    await fireEvent.press(screen.getByTestId('about-map'));
    expect(await screen.findByText(/Demo data: these areas are invented/)).toBeTruthy();
    queryClient.clear();
  });
});

describe('the agent\'s recommendation', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  async function compareWithPick(pickedBy: 'ai' | 'rules', fallbackReason: RouteAdvice['fallbackReason'] = null) {
    let picked = '';
    const compare = testServices.safetyMap.compareRoutes.bind(testServices.safetyMap);
    jest.spyOn(testServices.safetyMap, 'compareRoutes').mockImplementation(async (request) => {
      const result = await compare(request);
      const routes = result.routes.map((route, index) => ({
        ...route, durationSeconds: 600 * (index + 1), hotspotsPassed: 1,
      }));
      picked = routes[routes.length - 1].id;
      return { ...result, routes, recommendedRouteId: null, lowestExposureRouteId: routes[0].id,
        clearRouteId: null, advice: { caseId: 'p', status: 'pending' as const } };
    });
    jest.spyOn(testServices.safetyMap, 'getRouteAdvice').mockImplementation(async () => ({
      caseId: 'p', status: 'ready', source: fallbackReason ? 'template' : 'route_risk_agent', language: 'en',
      evidenceQuality: 'limited', fallbackReason,
      advice: 'We recommend the last route, with the lowest reported exposure.', recommendedRouteId: picked, pickedBy,
    }));
    const rendered = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await pick('planner-origin', 'Kollupitiya Railway', 'Kollupitiya Railway Station');
    await pick('planner-destination', 'Fort', 'Colombo Fort Railway Station');
    await fireEvent.press(screen.getByText('Compare routes'));
    await screen.findByText(/We recommend the last route/);
    return rendered;
  }

  it('marks and selects the route the AI picked', async () => {
    const { queryClient } = await compareWithPick('ai');
    const cards = screen.getAllByLabelText(/\. \d+ min$/);
    await waitFor(() => { expect(cards[cards.length - 1].props.accessibilityState.selected).toBe(true); });
    expect(screen.getAllByText('Suggested').length).toBeGreaterThan(0);
    expect(screen.getByText('AI estimate')).toBeTruthy();
    queryClient.clear();
  });

  it.each([
    ['single_route', /Only one route to compare/, false],
    ['nothing_reported', /Nothing is reported on these routes/, false],
    ['ai_unavailable', /The AI is unavailable right now/, true],
    ['check_failed', /did not pass its check/, true],
  ] as const)('says why there is no AI advice: %s', async (reason, words, retry) => {
    const { queryClient } = await compareWithPick('rules', reason);
    expect(screen.getByText(words)).toBeTruthy();
    expect(screen.queryByText(/No AI model was used/)).toBeNull();
    expect(screen.queryByText('Try again') !== null).toBe(retry);
    queryClient.clear();
  });

  it('does not call the advice AI when the rules chose it', async () => {
    const { queryClient } = await compareWithPick('rules');
    expect(screen.getByText('Estimate')).toBeTruthy();
    expect(screen.getByText(/No AI model was used/)).toBeTruthy();
    expect(screen.queryByText('AI estimate')).toBeNull();
    queryClient.clear();
  });
});

describe('a place field', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });

  it('takes typing again straight after the cross, without leaving the field', async () => {
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await pick('planner-origin', 'Kollupitiya Railway', 'Kollupitiya Railway Station');
    const field = screen.getByTestId('planner-origin');
    await fireEvent(field, 'focus');
    await fireEvent.press(screen.getByLabelText('Clear Start'));
    // No new focus event: the cursor never left.
    await fireEvent.changeText(screen.getByTestId('planner-origin'), 'Fort');
    expect(screen.getByTestId('planner-origin').props.value).toBe('Fort');
    expect(await screen.findByText('Colombo Fort Railway Station')).toBeTruthy();
    queryClient.clear();
  });
});

describe('backend wire contract', () => {
  it('maps the journeys API response into the app model', () => {
    const result = routeComparisonResultSchema.parse({
      country: 'lk', region: 'lk', mode: 'walk', time_period: 'night',
      routes: [{
        id: 'route-1', role: 'fastest', time_minutes: 12.5, distance_km: 1.01, extra_minutes: 0, exposure_count: 1,
        exposure_score: 22.3, recommended: false, reasoning: 'Route 1: the fastest option, passes 1 reported area.',
        geometry: [{ lat: 6.9, lng: 79.85 }, { lat: 6.91, lng: 79.85 }], incident_categories: [], safety_concerns: [],
      }],
      recommended_route_id: null, lowest_exposure_route_id: 'route-1', clear_route_id: null,
      origin_in_reported_area: true, destination_in_reported_area: false, evidence_level: 'limited',
      uses_street_network: true, pedestrian_profile_available: false, hotspot_data_available: true,
      reason_codes: ['fastest_already_clear', 'origin_in_reported_area'], reasoning: 'x',
      advice: { case_id: 'abc', status: 'pending' }, extra_time: 'more',
      extra_time_limits: { default: 5, more: 10 }, hidden_route: { extra_minutes: 24, extra_time: 'any' },
    });
    expect(result).toMatchObject({ extraTime: 'more', extraTimeLimits: { default: 5, more: 10 },
      hiddenRoute: { extraMinutes: 24, extraTime: 'any' } });
    expect(result.routes[0]).toMatchObject({
      durationSeconds: 750, distanceMeters: 1010, hotspotsPassed: 1,
      geometry: [{ latitude: 6.9, longitude: 79.85 }, { latitude: 6.91, longitude: 79.85 }],
    });
    expect(result.advice).toEqual({ caseId: 'abc', status: 'pending' });
    expect(placeSuggestionSchema.parse({ id: 'p', name: 'Fort', context: 'Colombo', location: { lat: 6.93, lng: 79.85 } })
      .coordinate).toEqual({ latitude: 6.93, longitude: 79.85 });
    expect(routeAdviceSchema.safeParse({ case_id: 'c', status: 'ready', advice: 'x', source: 'template',
      estimate: false }).success).toBe(false);
  });
});
