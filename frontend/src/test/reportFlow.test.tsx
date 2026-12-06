import { fireEvent, screen, waitFor } from '@testing-library/react-native';
import * as Location from 'expo-location';

import { RootNavigator } from '../app/navigation/RootNavigator';
import i18n from '../i18n';
import { useReportingDraft } from '../features/reporting/reportDraft';
import type { ReportingDraft } from '../features/reporting/reportDraftState';
import { ReportWhenScreen } from '../features/reporting/screens/ReportWhenScreen';
import { renderWithProviders } from './renderWithProviders';

async function openWhenScreen(description = 'I need to report an incident.') {
  const rendered = await renderWithProviders(<RootNavigator />);
  await fireEvent.press(screen.getByLabelText('Report incident tab'));
  await screen.findByText('What happened?');
  await fireEvent.changeText(screen.getByLabelText('What happened?'), description);
  await fireEvent.press(screen.getByText('Next'));
  await fireEvent.press(await screen.findByText('This happened to me'));
  await fireEvent.press(screen.getByText('Next'));
  await screen.findByText('When and where?');
  return rendered;
}

let observedLocation: ReportingDraft['location'];

function LocationProbe() {
  observedLocation = useReportingDraft().draft.location;
  return null;
}

describe('report When and where screen', () => {
  beforeEach(async () => {
    jest.clearAllMocks();
    observedLocation = undefined;
    await i18n.changeLanguage('en');
  });

  it('defers incident-time questions until the description is analysed', async () => {
    const { queryClient } = await openWhenScreen();
    expect(screen.queryByRole('radio', { name: 'Not sure' })).toBeNull();
    expect(screen.queryByRole('radio', { name: 'Morning' })).toBeNull();
    queryClient.clear();
  });

  it('accepts a date without a clock time and routes to Consent', async () => {
    const { queryClient } = await openWhenScreen();
    await fireEvent.press(screen.getByText('Add exact date or time (optional)'));
    await fireEvent.changeText(screen.getByPlaceholderText('YYYY-MM-DD'), '2020-05-01');
    expect(screen.getByRole('button', { name: 'Next' }).props.accessibilityState.disabled).toBe(false);
    await fireEvent.press(screen.getByText('Next'));
    expect(screen.getByText('Next')).toBeTruthy();
    expect(screen.queryByText('Review and submit')).toBeNull();
    queryClient.clear();
  });

  it('rejects a future date', async () => {
    const { queryClient } = await openWhenScreen();
    await fireEvent.press(screen.getByText('Add exact date or time (optional)'));
    await fireEvent.changeText(screen.getByPlaceholderText('YYYY-MM-DD'), '2999-12-31');
    expect(await screen.findByText('Choose today or an earlier date.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Next' }).props.accessibilityState.disabled).toBe(true);
    queryClient.clear();
  });

  it('pre-selects an approximate location named in the description, and lets her remove it', async () => {
    const { queryClient } = await openWhenScreen('A man kept following me at the Pettah bus stand last night.');
    expect(await screen.findByText('Approximate location: near Pettah Central Bus Stand')).toBeTruthy();
    expect(screen.getByText("We chose this from your description. Please check it. If it's wrong, pick the location again or remove it.")).toBeTruthy();
    expect(screen.getByText('Open a larger map')).toBeTruthy();
    // The map is already open on this page, with the pin on the suggested place.
    expect(screen.getByTestId('Marker').props.coordinate).toEqual({ latitude: 6.9361, longitude: 79.8565 });
    await fireEvent.press(screen.getByText('Remove'));
    expect(screen.queryByText('Approximate location: near Pettah Central Bus Stand')).toBeNull();
    expect(screen.queryByTestId('MapView')).toBeNull();
    expect(screen.getByText('Pick incident location')).toBeTruthy();
    queryClient.clear();
  });

  it('lets her move the suggested pin on the page map', async () => {
    // A different description: each one is suggested for only once.
    const { queryClient } = await openWhenScreen('Someone grabbed my bag at the Pettah bus stand this morning.');
    await screen.findByText('Approximate location: near Pettah Central Bus Stand');
    await fireEvent(screen.getByTestId('Marker'), 'dragEnd',
      { nativeEvent: { coordinate: { latitude: 6.9401, longitude: 79.8501 } } });
    expect(await screen.findByText('Location selected on the map')).toBeTruthy();
    expect(screen.queryByText("We chose this from your description. Please check it. If it's wrong, pick the location again or remove it.")).toBeNull();
    expect(screen.getByTestId('Marker').props.coordinate).toEqual({ latitude: 6.9401, longitude: 79.8501 });
    await fireEvent(screen.getByTestId('MapView'), 'press',
      { nativeEvent: { coordinate: { latitude: 6.93, longitude: 79.86 } } });
    expect(screen.getByTestId('Marker').props.coordinate).toEqual({ latitude: 6.93, longitude: 79.86 });
    queryClient.clear();
  });

  it('suggests no location when the description names no place', async () => {
    const { queryClient } = await openWhenScreen('A man kept staring at me on the bus.');
    await waitFor(() => { expect(screen.getByText('Pick incident location')).toBeTruthy(); });
    expect(screen.queryByText(/Approximate location: near/)).toBeNull();
    queryClient.clear();
  });

  it('explains calmly when location permission is denied and keeps SOS reachable', async () => {
    jest.mocked(Location.requestForegroundPermissionsAsync).mockResolvedValueOnce({
      granted: false,
      status: 'denied',
    } as never);
    const { queryClient } = await openWhenScreen();
    await fireEvent.press(screen.getByText('Use my current location (approximate)'));
    expect((await screen.findAllByText('Location permission is off. You can choose a district instead.')).length).toBeGreaterThan(0);
    expect(screen.getByText('Open SOS options')).toBeTruthy();
    queryClient.clear();
  });

  it('keeps coordinates only in draft memory, never logs, query cache, or navigation params', async () => {
    const coordinates = { latitude: 6.12345, longitude: 79.98765 };
    jest.mocked(Location.requestForegroundPermissionsAsync).mockResolvedValueOnce({
      granted: true,
      status: 'granted',
    } as never);
    jest.mocked(Location.getCurrentPositionAsync).mockResolvedValueOnce({ coords: coordinates } as never);

    const navigation = {
      navigate: jest.fn(),
      goBack: jest.fn(),
      getParent: jest.fn(),
    };
    const route = { key: 'ReportWhen', name: 'ReportWhen', params: undefined };
    const consoleSpies = (['debug', 'info', 'log', 'warn', 'error'] as const)
      .map((method) => jest.spyOn(console, method).mockImplementation(() => undefined));
    const { queryClient } = await renderWithProviders(
      <>
        <ReportWhenScreen navigation={navigation as never} route={route as never} />
        <LocationProbe />
      </>,
    );

    try {
      await fireEvent.press(screen.getByText('Use my current location (approximate)'));
      await waitFor(() => {
        expect(observedLocation).toEqual({ kind: 'approximate', latitude: 6.12, longitude: 79.99 });
      });
      expect(Location.getCurrentPositionAsync).toHaveBeenCalledWith({ accuracy: Location.Accuracy.Balanced });
      expect(navigation.navigate).not.toHaveBeenCalled();
      expect(queryClient.getQueryCache().getAll().some((query) =>
        JSON.stringify([query.queryKey, query.state]).includes('6.12')
        || JSON.stringify([query.queryKey, query.state]).includes('79.99'),
      )).toBe(false);
      expect(consoleSpies.flatMap((spy) => spy.mock.calls).flat().join(' ')).not.toContain('6.12');
      expect(consoleSpies.flatMap((spy) => spy.mock.calls).flat().join(' ')).not.toContain('79.99');

      await fireEvent.press(screen.getByText('Next'));
      expect(navigation.navigate).toHaveBeenCalledWith('ReportConsent');
      expect(JSON.stringify(navigation.navigate.mock.calls)).not.toContain('6.12');
      expect(JSON.stringify(navigation.navigate.mock.calls)).not.toContain('79.99');
    } finally {
      consoleSpies.forEach((spy) => { spy.mockRestore(); });
      queryClient.clear();
    }
  });
});
