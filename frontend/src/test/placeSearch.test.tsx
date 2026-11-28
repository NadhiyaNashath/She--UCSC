import { fireEvent, screen } from '@testing-library/react-native';

import { SafetyMapScreen } from '../features/safety';
import i18n from '../i18n';
import { testServices } from './fakes/services';
import { renderWithProviders } from './renderWithProviders';

describe('place search', () => {
  beforeEach(async () => { await i18n.changeLanguage('en'); });
  afterEach(() => { jest.restoreAllMocks(); });

  it('waits for three letters, to spare the free search services', async () => {
    const search = jest.spyOn(testServices.places, 'searchPlaces');
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await fireEvent(screen.getByTestId('planner-destination'), 'focus');
    await fireEvent.changeText(screen.getByTestId('planner-destination'), 'Fo');
    await new Promise((resolve) => { setTimeout(resolve, 600); });
    expect(search).not.toHaveBeenCalled();
    await fireEvent.changeText(screen.getByTestId('planner-destination'), 'For');
    await screen.findByText('Colombo Fort Railway Station', {}, { timeout: 3000 });
    expect(search).toHaveBeenCalledTimes(1);
    queryClient.clear();
  });

  it('credits the backup provider beside its results', async () => {
    jest.spyOn(testServices.places, 'searchPlaces').mockResolvedValue([{
      id: 'g-1', name: 'Fictional Corner', context: 'Colombo', coordinate: { latitude: 6.9, longitude: 79.86 },
      attribution: 'Powered by Geoapify · © OpenStreetMap contributors',
    }]);
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await fireEvent(screen.getByTestId('planner-destination'), 'focus');
    await fireEvent.changeText(screen.getByTestId('planner-destination'), 'Fiction');
    expect(await screen.findByText(/Powered by Geoapify/, {}, { timeout: 3000 })).toBeTruthy();
    queryClient.clear();
  });

  it('keeps a long chosen name on one line inside its box', async () => {
    const name = 'Fictional Memorial Auditorium and Sports Complex - Fictional College';
    jest.spyOn(testServices.places, 'searchPlaces').mockResolvedValue([{
      id: 'long', name, context: 'Colombo', coordinate: { latitude: 6.9, longitude: 79.86 },
    }]);
    const { queryClient } = await renderWithProviders(<SafetyMapScreen />);
    await screen.findByTestId('about-map');
    await fireEvent(screen.getByTestId('planner-destination'), 'focus');
    await fireEvent.changeText(screen.getByTestId('planner-destination'), 'Fiction');
    await fireEvent.press(await screen.findByText(name, {}, { timeout: 3000 }));
    const shown = screen.getByTestId('planner-destination-chosen', { includeHiddenElements: true });
    expect(shown.props.numberOfLines).toBe(1);
    // Editing again shows the input's own text.
    await fireEvent(screen.getByTestId('planner-destination'), 'focus');
    expect(screen.queryByTestId('planner-destination-chosen', { includeHiddenElements: true })).toBeNull();
    queryClient.clear();
  });
});
