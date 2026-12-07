import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { I18nextProvider } from 'react-i18next';
import { PaperProvider } from 'react-native-paper';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { useAuth } from '../features/account/authContext';
import { ReportHistoryScreen } from '../features/reporting/screens/ReportHistoryScreen';
import i18n from '../i18n';
import { ApiError } from '../services/api/ApiError';
import type { ReportHistoryResponse } from '../services/contracts/reporting';
import { theme } from '../shared/theme/theme';
import { testServices } from './fakes/services';

jest.mock('../features/account/authContext', () => ({ useAuth: jest.fn() }));
const requestLogin = jest.fn();
const goBack = jest.fn();
const navigation = { goBack } as never;
const route = { key: 'history', name: 'ReportHistory' } as const;
const row = {
  report_id: '00000000-0000-4000-8000-000000000001', reference_code: 'SS-FICTIONAL',
  country: 'lk', region: 'western', received_at: '2026-11-28T10:00:00Z',
  status: 'received', redacted_source_text: 'Fictional incident near [PHONE_1].',
  severity: 'high',
  analysis_state: 'completed', integrity_state: 'partial',
} satisfies ReportHistoryResponse['items'][number];
let client: QueryClient;
let list: jest.SpyInstance;
function auth(id: string | null) {
  jest.mocked(useAuth).mockReturnValue({
    user: id ? { id, name: 'Fictional user', email: 'fictional@example.invalid' } : null,
    status: 'ready', error: null, requestLogin,
    logIn: jest.fn(), signUp: jest.fn(), verifyEmail: jest.fn(), resendEmailCode: jest.fn(), logOut: jest.fn(),
  });
}
function content() {
  return <QueryClientProvider client={client}><I18nextProvider i18n={i18n}>
    <PaperProvider theme={theme}><SafeAreaProvider>
      <ReportHistoryScreen navigation={navigation} route={route} />
    </SafeAreaProvider></PaperProvider>
  </I18nextProvider></QueryClientProvider>;
}
beforeEach(async () => {
  await i18n.changeLanguage('en');
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  list = jest.spyOn(testServices.reports, 'listReports');
  requestLogin.mockClear(); goBack.mockClear(); auth('owner-a');
});
afterEach(() => { client.clear(); list.mockRestore(); });

it('shows stored states, prepared text, and fetches another page with its cursor', async () => {
  list.mockResolvedValueOnce({ mode: 'api', data: { items: [row], next_cursor: 'next-page' } });
  list.mockResolvedValueOnce({ mode: 'api', data: { items: [{ ...row, report_id: '00000000-0000-4000-8000-000000000002',
    reference_code: 'SS-WITHDRAWN', status: 'withdrawn' }], next_cursor: null } });
  await render(content());
  expect(await screen.findByText('SS-FICTIONAL')).toBeTruthy();
  expect(screen.getByText('Received')).toBeTruthy();
  expect(screen.getByText('Severity: High')).toBeTruthy();
  expect(screen.queryByText('Analysis: Completed')).toBeNull();
  expect(screen.queryByText('Integrity checks: Partially completed')).toBeNull();
  await fireEvent.press(screen.getByText('View details'));
  expect(screen.getByText('Hide details')).toBeTruthy();
  expect(screen.getByText(row.redacted_source_text).props.numberOfLines).toBeUndefined();
  await fireEvent.press(screen.getByText('Load more'));
  expect(await screen.findByText('SS-WITHDRAWN')).toBeTruthy();
  expect(screen.getByText('Withdrawn')).toBeTruthy();
  expect(screen.queryByText('Load more')).toBeNull();
  expect(list).toHaveBeenLastCalledWith({ cursor: 'next-page', limit: 20 },
    expect.objectContaining({ userId: 'owner-a', signal: expect.anything() }));
  await fireEvent.press(screen.getByText('Back')); expect(goBack).toHaveBeenCalled();
});

it('shows a retryable error then the empty state', async () => {
  list.mockRejectedValueOnce(new ApiError('network', 'Offline'));
  list.mockResolvedValueOnce({ mode: 'api', data: { items: [], next_cursor: null } });
  await render(content());
  expect(await screen.findByText('Unable to load your reports. Please try again.')).toBeTruthy();
  await fireEvent.press(screen.getByText('Refresh'));
  expect(await screen.findByText('You have not submitted any reports yet.')).toBeTruthy();
});

it.each([
  ['escalated', 'Escalated for review'], ['in_review', 'Under review'],
  ['info_requested', 'More information requested'], ['confirmed', 'Confirmed'],
  ['dismissed', 'Dismissed'],
] as const)('shows the stored %s status without processing labels', async (status, label) => {
  list.mockResolvedValue({ mode: 'api', data: { items: [{ ...row, status, severity: null }], next_cursor: null } });
  await render(content());
  expect(await screen.findByText(label)).toBeTruthy();
  expect(screen.queryByText(/Severity:/)).toBeNull();
  expect(screen.queryByText(/Analysis:|Integrity checks:/)).toBeNull();
});

it('hides severity on a withdrawn report', async () => {
  list.mockResolvedValue({ mode: 'api', data: { items: [{ ...row, status: 'withdrawn' }], next_cursor: null } });
  await render(content());
  expect(await screen.findByText('Withdrawn')).toBeTruthy();
  expect(screen.queryByText(/Severity:/)).toBeNull();
});

it('keeps an old account history out of a new account screen, including a late response', async () => {
  let resolve!: (value: unknown) => void;
  list.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  list.mockResolvedValueOnce({ mode: 'api', data: { items: [], next_cursor: null } });
  const view = await render(content());
  auth('owner-b'); await view.rerender(content());
  expect(await screen.findByText('You have not submitted any reports yet.')).toBeTruthy();
  await act(async () => { resolve({ mode: 'api', data: { items: [row], next_cursor: null } }); });
  expect(screen.queryByText('SS-FICTIONAL')).toBeNull();
  expect(list).toHaveBeenLastCalledWith(expect.anything(), expect.objectContaining({ userId: 'owner-b' }));
});

it('hides previously loaded reports if authentication expires during refresh', async () => {
  list.mockResolvedValueOnce({ mode: 'api', data: { items: [row], next_cursor: null } });
  list.mockRejectedValueOnce(new ApiError('unauthorized', 'Expired', 401));
  await render(content());
  expect(await screen.findByText('SS-FICTIONAL')).toBeTruthy();
  await fireEvent.press(screen.getByText('Refresh'));
  expect(await screen.findByText('Sign in again to see your reports.')).toBeTruthy();
  expect(screen.queryByText('SS-FICTIONAL')).toBeNull();
  await fireEvent.press(screen.getByText('Sign in')); expect(requestLogin).toHaveBeenCalledTimes(1);
});

it('does not request history when signed out', async () => {
  auth(null); await render(content());
  expect(screen.getByText('Sign in again to see your reports.')).toBeTruthy();
  expect(list).not.toHaveBeenCalled();
});

it('clearly labels sample data', async () => {
  list.mockResolvedValue({ mode: 'demo', data: { items: [row], next_cursor: null } });
  await render(content());
  await waitFor(() => expect(screen.getByText('Sample report history. These are not your submitted reports.')).toBeTruthy());
});

it.each([
  ['under_review', 'Under review'],
  ['needs_more_information', 'Needs more information'],
  ['possible_duplicate', 'Possible duplicate'],
] as const)('shows the neutral %s notice only inside report details', async (integrity_status, label) => {
  list.mockResolvedValue({ mode: 'api', data: { items: [{ ...row, integrity_status }], next_cursor: null } });
  await render(content());
  expect(await screen.findByText('SS-FICTIONAL')).toBeTruthy();
  expect(screen.queryByText(label)).toBeNull();
  await fireEvent.press(screen.getByText('View details'));
  expect(screen.getByText(label)).toBeTruthy();
  expect(screen.queryByText(/fraud|fraudulent/i)).toBeNull();
  await fireEvent.press(screen.getByText('Hide details'));
  expect(screen.queryByText(label)).toBeNull();
});

it.each(['withdrawn', 'confirmed', 'dismissed'] as const)('hides stale duplicate notices on %s reports', async (status) => {
  list.mockResolvedValue({ mode: 'api', data: { items: [{ ...row, status,
    integrity_status: 'possible_duplicate' }], next_cursor: null } });
  await render(content());
  await screen.findByText('SS-FICTIONAL');
  await fireEvent.press(screen.getByText('View details'));
  expect(screen.queryByText('Possible duplicate')).toBeNull();
});

it('shows no notice for an older history response without integrity_status', async () => {
  list.mockResolvedValue({ mode: 'api', data: { items: [row], next_cursor: null } });
  await render(content());
  await screen.findByText('SS-FICTIONAL');
  await fireEvent.press(screen.getByText('View details'));
  expect(screen.queryByText('Possible duplicate')).toBeNull();
  expect(screen.queryByText('Needs more information')).toBeNull();
  expect(screen.queryByText('Under review')).toBeNull();
});
