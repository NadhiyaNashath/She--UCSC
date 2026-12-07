import { screen } from '@testing-library/react-native';

import { env } from '../config/env';
import { RecurringIncidentWarnings } from '../features/safety/components/RecurringIncidentWarnings';
import { createApiClient } from '../services/api/client';
import { renderWithProviders } from './renderWithProviders';

jest.mock('../services/api/client', () => ({ createApiClient: jest.fn() }));

const request = jest.fn();
beforeEach(() => {
  env.dataMode = 'api';
  jest.mocked(createApiClient).mockReturnValue({ request });
  request.mockReset();
});
afterEach(() => { env.dataMode = 'mock'; });

it('displays reviewed area warnings with a current-condition limitation', async () => {
  request.mockResolvedValue({ items: [{ id: 'pattern', incident_type: 'verbal_harassment', region: 'western',
    latitude: 6.9, longitude: 79.8, window_days: 30 }] });
  const { queryClient } = await renderWithProviders(<RecurringIncidentWarnings />);
  expect(await screen.findByText('Reviewed recurring incidents')).toBeTruthy();
  expect(screen.getByText(/not a prediction of current conditions/)).toBeTruthy();
  expect(screen.getByText(/Verbal harassment.*6.900, 79.800/)).toBeTruthy();
  queryClient.clear();
});

it('does not display an area warning when none is published', async () => {
  request.mockResolvedValue({ items: [] });
  const { queryClient } = await renderWithProviders(<RecurringIncidentWarnings />);
  expect(screen.queryByText('Reviewed recurring incidents')).toBeNull();
  queryClient.clear();
});
