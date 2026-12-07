import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { createNavigationContainerRef, NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import * as Clipboard from 'expo-clipboard';
import { I18nextProvider } from 'react-i18next';
import { PaperProvider, Text } from 'react-native-paper';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { MainTabParamList, ReportStackParamList, RootStackParamList } from '../app/navigation/navigation.types';
import { useAuth } from '../features/account/authContext';
import { ReportNavigator } from '../features/reporting/ReportNavigator';
import { ReportDraftProvider, useReportingDraft } from '../features/reporting/reportDraft';
import type { ReportingReceiptSummary } from '../features/reporting/reportDraftState';
import { ApiError } from '../services/api/ApiError';
import type {
  PreparationResponse,
  PrepareReportRequest,
  ReportReceipt,
} from '../services/contracts/reporting';
import i18n from '../i18n';
import { theme } from '../shared/theme/theme';
import { tokens } from '../shared/theme/tokens';
import { testServices } from './fakes/services';

jest.mock('../features/account/authContext', () => ({ useAuth: jest.fn() }));
jest.mock('expo-clipboard', () => ({ setStringAsync: jest.fn(async () => undefined) }));
jest.mock('expo-crypto', () => {
  let counter = 0;
  return {
    randomUUID: jest.fn(() => {
      counter += 1;
      return `00000000-0000-4000-8000-${counter.toString(16).padStart(12, '0')}`;
    }),
  };
});

const RAW_TEXT = 'Private report words that should not appear after submission.';
const REDACTED_TEXT = 'A redacted account of what happened.';
const ENGLISH_TEXT = 'A translated account.';
const REPORT_ID = '00000000-0000-4000-8000-000000000201';
const REFERENCE_CODE = 'SS-2026-0001';
const notice = {
  published: true as const,
  text_needs_native_review: false,
  title: 'Consent title',
  intro: 'Consent introduction.',
  option_anonymous_label: 'Stay anonymous',
  option_anonymous_text: 'Your name will not be shared.',
  option_share_label: 'Share my identity',
  option_share_text: 'Your name may be shared.',
  footer: 'You can change this later.',
};

const RootStack = createNativeStackNavigator<RootStackParamList>();
const Tabs = createBottomTabNavigator<MainTabParamList>();

let receiptSnapshot: ReportingReceiptSummary | undefined;

function preparation(request: PrepareReportRequest): PreparationResponse {
  const createdAt = new Date();
  return {
    preparation_id: '00000000-0000-4000-8000-000000000101',
    draft_id: request.draft_id,
    source_revision: request.source_revision,
    country: request.country,
    region: request.region,
    status: 'ready',
    created_at: createdAt.toISOString(),
    expires_at: new Date(createdAt.getTime() + 30 * 60_000).toISOString(),
    redacted_source_text: REDACTED_TEXT,
    english_text: ENGLISH_TEXT,
    language: 'si',
    language_source: 'detected',
    translation_status: 'translated',
    integrity_context: { status: 'assessed', period: 'morning', clock_time: '10:00', street_lighting: null },
  };
}

function receipt(
  identitySharing: ReportReceipt['consent']['choice'] = 'anonymous',
  status: ReportReceipt['status'] = 'received',
): ReportReceipt {
  const decidedAt = new Date().toISOString();
  return {
    report_id: REPORT_ID,
    reference_code: REFERENCE_CODE,
    status,
    received_at: decidedAt,
    source_revision: 2,
    input_method: 'text',
    subject: 'me',
    country: 'lk',
    region: 'lk',
    redacted_source_text: REDACTED_TEXT,
    english_text: ENGLISH_TEXT,
    language: 'si',
    language_source: 'detected',
    translation_status: 'translated',
    time: { period: 'unknown' },
    consent: {
      choice: identitySharing,
      consent_notice_version: 'v1',
      notice_locale: 'en',
      decided_at: decidedAt,
    },
  };
}

function authValue(userId = 'reporter') {
  return {
    status: 'ready' as const,
    user: { id: userId, name: 'Reporter', email: '' },
    error: null,
    logIn: jest.fn(),
    signUp: jest.fn(), verifyEmail: jest.fn(), resendEmailCode: jest.fn(),
    logOut: jest.fn(),
    requestLogin: jest.fn(),
  };
}

function DraftProbe() {
  const { reportingReceipt } = useReportingDraft();
  receiptSnapshot = reportingReceipt;
  return null;
}

function EmptyRoute() {
  return <Text>Home route</Text>;
}

function TestTabs() {
  return (
    <Tabs.Navigator initialRouteName="Report" screenOptions={{ headerShown: false }}>
      <Tabs.Screen name="Home" component={EmptyRoute} />
      <Tabs.Screen name="Report" component={ReportNavigator} />
      <Tabs.Screen name="SafetyMap" component={EmptyRoute} />
      <Tabs.Screen name="Account" component={EmptyRoute} />
    </Tabs.Navigator>
  );
}

function TestRootNavigator() {
  return (
    <RootStack.Navigator initialRouteName="MainTabs" screenOptions={{ headerShown: false }}>
      <RootStack.Screen name="MainTabs" component={TestTabs} />
      <RootStack.Screen name="Sos" component={EmptyRoute} />
    </RootStack.Navigator>
  );
}

function testTree(navigationRef: ReturnType<typeof createNavigationContainerRef<RootStackParamList>>) {
  return (
    <I18nextProvider i18n={i18n}>
      <PaperProvider theme={theme}>
        <SafeAreaProvider>
          <ReportDraftProvider>
            <DraftProbe />
            <NavigationContainer ref={navigationRef}>
              <TestRootNavigator />
            </NavigationContainer>
          </ReportDraftProvider>
        </SafeAreaProvider>
      </PaperProvider>
    </I18nextProvider>
  );
}

function mockServices() {
  return {
    notice: jest.spyOn(testServices.reports, 'getConsentNotice')
      .mockResolvedValue({ mode: 'api', data: notice }),
    prepare: jest.spyOn(testServices.reports, 'prepareReport')
      .mockImplementation(async (request) => ({ mode: 'api', data: preparation(request) })),
    create: jest.spyOn(testServices.reports, 'createReport')
      .mockImplementation(async (request) => ({
        mode: 'api',
        data: receipt(request.identity_sharing),
      })),
    updateConsent: jest.spyOn(testServices.reports, 'updateConsent')
      .mockResolvedValue({
        mode: 'api',
        data: { consent_id: '00000000-0000-4000-8000-000000000301', replayed: false },
      }),
    withdraw: jest.spyOn(testServices.reports, 'withdrawReport')
      .mockResolvedValue({ mode: 'api', data: receipt('anonymous', 'withdrawn') }),
    delete: jest.spyOn(testServices.reports, 'deleteReport')
      .mockResolvedValue({ mode: 'api', data: undefined }),
    tap: jest.spyOn(testServices.reports, 'addTapDetails')
      .mockResolvedValue({
        mode: 'api',
        data: { addition_id: '00000000-0000-4000-8000-000000000401', created: true, kind: 'tap_details' },
      }),
  };
}

async function enterReview(
  navigationRef: ReturnType<typeof createNavigationContainerRef<RootStackParamList>>,
  identitySharing: 'anonymous' | 'share_identity' = 'anonymous',
  preparedText = REDACTED_TEXT,
  rawText = RAW_TEXT,
) {
  await render(testTree(navigationRef));
  await screen.findByLabelText('What happened?');
  await fireEvent.changeText(screen.getByLabelText('What happened?'), rawText);
  await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
  await fireEvent.press(await screen.findByText('This happened to me'));
  await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
  await screen.findByText('When and where?');
  await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
  await screen.findByText('Consent title');
  if (identitySharing === 'share_identity') {
    await fireEvent.press(screen.getByRole('radio', { name: 'Share my identity' }));
  }
  await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
  await screen.findByText(preparedText);
}

async function enterConfirmation(
  navigationRef: ReturnType<typeof createNavigationContainerRef<RootStackParamList>>,
  identitySharing: 'anonymous' | 'share_identity' = 'anonymous',
) {
  await enterReview(navigationRef, identitySharing);
  await fireEvent.press(screen.getByRole('button', { name: 'Submit report' }));
  await screen.findByText('Your report was received');
}

describe('report confirmation screen', () => {
  beforeEach(async () => {
    jest.clearAllMocks();
    receiptSnapshot = undefined;
    await i18n.changeLanguage('en');
    jest.mocked(useAuth).mockReturnValue(authValue());
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('requires missing time and then streetlights after an evening answer, without skip choices', async () => {
    const mocked = mockServices();
    mocked.prepare.mockImplementation(async (request) => ({ mode: 'api', data: {
      ...preparation(request), integrity_context: { status: 'unavailable', period: null, clock_time: null, street_lighting: null },
    } }));
    await enterReview(createNavigationContainerRef<RootStackParamList>());
    expect(screen.getByRole('button', { name: 'Submit report' })).toBeDisabled();
    expect(screen.queryByText('What was the street-light condition? (required)')).toBeNull();
    expect(screen.queryByRole('radio', { name: 'Not sure' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Skip' })).toBeNull();
    await fireEvent.press(screen.getByRole('radio', { name: 'Evening (5 pm–8:59 pm)' }));
    await screen.findByText('What was the street-light condition? (required)');
    expect(screen.getByRole('button', { name: 'Submit report' })).toBeDisabled();
    await fireEvent.press(screen.getByRole('radio', { name: 'Working' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Submit report' }));
    await screen.findByText('Your report was received');
    expect(mocked.create.mock.calls[0][0]).toMatchObject({ time: { period: 'evening' }, street_lighting: 'working' });
  });

  it('does not ask for streetlights for 5:30 pm even when the extracted period is evening', async () => {
    const mocked = mockServices();
    mocked.prepare.mockImplementation(async (request) => ({ mode: 'api', data: {
      ...preparation(request), integrity_context: { status: 'assessed', period: 'evening', clock_time: '17:30', street_lighting: null },
    } }));
    await enterReview(createNavigationContainerRef<RootStackParamList>());
    expect(screen.queryByText('Required details')).toBeNull();
    expect(screen.queryByText('Roughly when did this happen? (required)')).toBeNull();
    expect(screen.queryByText('What was the street-light condition? (required)')).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Submit report' }));
    await screen.findByText('Your report was received');
    expect(mocked.create.mock.calls[0][0]).toMatchObject({ time: { period: 'evening', clock_time: '17:30' } });
    expect(mocked.create.mock.calls[0][0]).not.toHaveProperty('street_lighting');
  });

  it('asks neither question when the description provides nighttime and streetlight condition', async () => {
    const mocked = mockServices();
    mocked.prepare.mockImplementation(async (request) => ({ mode: 'api', data: {
      ...preparation(request), integrity_context: { status: 'assessed', period: 'night', clock_time: '21:00', street_lighting: 'dim' },
    } }));
    await enterReview(createNavigationContainerRef<RootStackParamList>());
    expect(screen.queryByText('Required details')).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Submit report' }));
    await screen.findByText('Your report was received');
    expect(mocked.create.mock.calls[0][0]).toMatchObject({ street_lighting: 'dim', time: { clock_time: '21:00', period: 'night' } });
  });

  it('shows a red warning under the text even if preparation changes repetitive input', async () => {
    const mocked = mockServices(); // Preparation returns an ordinary-looking redacted copy.
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterReview(navigationRef, 'anonymous', REDACTED_TEXT, 'aaaaaaaaaaaaaaaaaaaaa');
    const warning = await screen.findByText('Your report contains repeated text. Adding a short description of what happened may help. You can edit it or submit it as it is.');
    expect(warning.parent).toHaveStyle({ backgroundColor: tokens.colors.status.errorContainer });
    expect(mocked.create).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByRole('button', { name: 'Submit report' }));
    await screen.findByText('Check your report');
    expect(mocked.create).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByRole('button', { name: 'Submit anyway' }));
    await screen.findByText('Your report was received');
    expect(mocked.create).toHaveBeenCalledTimes(1);
  });

  it('shows Your text and omits the permanent reminder for an ordinary report', async () => {
    mockServices();
    await enterReview(createNavigationContainerRef<RootStackParamList>());
    expect(screen.getByRole('header', { name: 'Your text' })).toBeTruthy();
    expect(screen.queryByText('Your text with personal details hidden')).toBeNull();
    expect(screen.queryByText('Check for names or numbers we may have missed. You can edit your text if anything is still visible.')).toBeNull();
  });

  it('uses the hidden-details heading when the displayed text contains personal placeholders', async () => {
    const mocked = mockServices();
    const text = 'Contact [EMAIL_1] about the incident with [PERSON_1].';
    mocked.prepare.mockImplementation(async (request) => ({
      mode: 'api', data: { ...preparation(request), redacted_source_text: text },
    }));
    await enterReview(createNavigationContainerRef<RootStackParamList>(), 'anonymous', text);
    expect(screen.getByRole('header', { name: 'Your text with personal details hidden' })).toBeTruthy();
    expect(screen.queryByText('Check for names or numbers we may have missed. You can edit your text if anything is still visible.')).toBeNull();
  });

  it.each(['cat cat cat cat dog dog dog dog', 'aaaaaaaaaaaaaaaaaaaaa'])(
    'warns at final submission but still allows submitting: %s', async (repeated) => {
    const mocked = mockServices();
    mocked.prepare.mockImplementation(async (request) => ({
      mode: 'api', data: { ...preparation(request), redacted_source_text: repeated },
    }));
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterReview(navigationRef, 'anonymous', repeated);
    await fireEvent.press(screen.getByRole('button', { name: 'Submit report' }));
    await screen.findByText('Check your report');
    expect(mocked.create).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByRole('button', { name: 'Submit anyway' }));
    await screen.findByText('Your report was received');
    expect(mocked.create).toHaveBeenCalledTimes(1);
    expect(mocked.create.mock.calls[0][0]).not.toHaveProperty('skip_integrity');
    expect(mocked.create.mock.calls[0][1]).toMatch(/^[0-9a-f-]{36}$/);
  });

  it('lets the user return to editing without submitting a repetitive report', async () => {
    const mocked = mockServices();
    const repeated = 'aaaaaaaaaaaaaa bbbbbbbbbbbb cccccccc aaaaaaa';
    mocked.prepare.mockImplementation(async (request) => ({
      mode: 'api', data: { ...preparation(request), redacted_source_text: repeated },
    }));
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterReview(navigationRef, 'anonymous', repeated);
    await fireEvent.press(screen.getByRole('button', { name: 'Submit report' }));
    await screen.findByText('Check your report');
    await fireEvent.press(screen.getByRole('button', { name: 'Edit report' }));
    expect(await screen.findByLabelText('What happened?')).toHaveProp('value', RAW_TEXT);
    expect(mocked.create).not.toHaveBeenCalled();
    await fireEvent.changeText(screen.getByLabelText('What happened?'), 'A different report about a fictional incident.');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('This happened to me');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('When and where?');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('Consent title');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText(repeated);
    await fireEvent.press(screen.getByRole('button', { name: 'Submit report' }));
    await screen.findByText('Check your report');
    expect(mocked.create).not.toHaveBeenCalled();
  });

  it('shows only notice-sourced anonymous wording and copies the reference code', async () => {
    mockServices();
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    expect(screen.getAllByText(notice.option_anonymous_text)).toHaveLength(2);
    expect(screen.queryByText(notice.option_share_text)).toBeNull();
    expect(screen.getByText(`Reference code: ${REFERENCE_CODE}`)).toBeTruthy();
    expect(screen.getByText(/Time received:/)).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Copy reference code' }));

    expect(Clipboard.setStringAsync).toHaveBeenCalledWith(REFERENCE_CODE);
    expect(await screen.findByText('Reference code copied.')).toBeTruthy();
  });

  it('shows the fetched shared-identity wording when identity sharing was chosen', async () => {
    mockServices();
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef, 'share_identity');

    expect(screen.getByText(notice.option_share_text)).toBeTruthy();
    expect(screen.queryByText(notice.option_anonymous_text)).toBeNull();
    expect(screen.getByText('Share my identity')).toBeTruthy();
  });

  it('sends the fetched notice version and locale when identity sharing changes', async () => {
    const mocked = mockServices();
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Change identity sharing' }));
    expect(screen.getByText(notice.option_share_text)).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Confirm' }));

    await screen.findByText('Your identity-sharing choice has been updated.');
    expect(mocked.updateConsent).toHaveBeenCalledTimes(1);
    expect(mocked.updateConsent.mock.calls[0][0]).toBe(REPORT_ID);
    expect(mocked.updateConsent.mock.calls[0][1]).toEqual({
      share_identity: true,
      notice_version: 'v1',
      notice_locale: 'en',
    });
    expect(mocked.updateConsent.mock.calls[0][2]).toMatch(/^[0-9a-f-]{36}$/);
    expect(mocked.updateConsent.mock.calls[0][3]).toEqual({ userId: 'reporter' });
    expect(screen.getByText(notice.option_share_text)).toBeTruthy();
  });

  it('retries an uncertain identity change with the same idempotency key', async () => {
    const mocked = mockServices();
    mocked.updateConsent
      .mockRejectedValueOnce(new ApiError('network', 'private network details', undefined, undefined, undefined, true))
      .mockResolvedValueOnce({
        mode: 'api',
        data: { consent_id: '00000000-0000-4000-8000-000000000302', replayed: false },
      });
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Change identity sharing' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Confirm' }));
    expect(await screen.findByText('We are not sure this worked. Try again.')).toBeTruthy();
    const firstKey = mocked.updateConsent.mock.calls[0][2];
    await fireEvent.press(screen.getByRole('button', { name: 'Try again' }));

    await screen.findByText('Your identity-sharing choice has been updated.');
    expect(mocked.updateConsent).toHaveBeenCalledTimes(2);
    expect(mocked.updateConsent.mock.calls[1][2]).toBe(firstKey);
    expect(mocked.updateConsent.mock.calls[1][1]).toEqual(mocked.updateConsent.mock.calls[0][1]);
  });

  it('marks a withdrawn report and disables sharing and withdrawal actions', async () => {
    const mocked = mockServices();
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Withdraw report' }));
    expect(screen.getByText('Withdrawing hides your report from reviewers and the map. You can still delete it.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Confirm' }));

    expect(await screen.findByText('Withdrawn')).toBeTruthy();
    expect(await screen.findByText('Your report is now withdrawn.')).toBeTruthy();
    expect(mocked.withdraw).toHaveBeenCalledWith(
      REPORT_ID,
      expect.stringMatching(/^[0-9a-f-]{36}$/),
      { userId: 'reporter' },
    );
    expect(screen.getByRole('button', { name: 'Change identity sharing' }).props.accessibilityState?.disabled).toBe(true);
    expect(screen.getByRole('button', { name: 'Withdraw report' }).props.accessibilityState?.disabled).toBe(true);
    expect(screen.getByRole('button', { name: 'Delete report permanently' }).props.accessibilityState?.disabled).toBe(false);
  });

  it('treats a missing report on delete as already gone and clears the receipt before returning home', async () => {
    const mocked = mockServices();
    mocked.delete.mockRejectedValue(new ApiError('not-found', 'private response'));
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Delete report permanently' }));
    expect(screen.getByText('Deleting permanently removes your report. This cannot be undone.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Confirm' }));

    expect(await screen.findByText('Your report has been deleted.')).toBeTruthy();
    expect(receiptSnapshot).toBeUndefined();
    expect(mocked.delete).toHaveBeenCalledWith(
      REPORT_ID,
      expect.stringMatching(/^[0-9a-f-]{36}$/),
      { userId: 'reporter' },
    );
    await fireEvent.press(screen.getAllByRole('button', { name: 'Done' })[1]);
    await waitFor(() => { expect(navigationRef.getCurrentRoute()?.name).toBe('Home'); });
    expect(receiptSnapshot).toBeUndefined();
  });

  it('retries an uncertain deletion with the same idempotency key', async () => {
    const mocked = mockServices();
    mocked.delete
      .mockRejectedValueOnce(new ApiError('timeout', 'private timeout details', undefined, undefined, undefined, true))
      .mockResolvedValueOnce({ mode: 'api', data: undefined });
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Delete report permanently' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Confirm' }));
    expect(await screen.findByText('We are not sure this worked. Try again.')).toBeTruthy();
    const firstKey = mocked.delete.mock.calls[0][1];
    await fireEvent.press(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByText('Your report has been deleted.')).toBeTruthy();
    expect(mocked.delete).toHaveBeenCalledTimes(2);
    expect(mocked.delete.mock.calls[1][1]).toBe(firstKey);
    expect(receiptSnapshot).toBeUndefined();
  });

  it('retries an uncertain withdrawal with the same idempotency key', async () => {
    const mocked = mockServices();
    mocked.withdraw
      .mockRejectedValueOnce(new ApiError('timeout', 'private timeout details', undefined, undefined, undefined, true))
      .mockResolvedValueOnce({ mode: 'api', data: receipt('anonymous', 'withdrawn') });
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Withdraw report' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Confirm' }));
    expect(await screen.findByText('We are not sure this worked. Try again.')).toBeTruthy();
    const firstKey = mocked.withdraw.mock.calls[0][1];
    await fireEvent.press(screen.getByRole('button', { name: 'Try again' }));

    await screen.findByText('Your report is now withdrawn.');
    expect(mocked.withdraw).toHaveBeenCalledTimes(2);
    expect(mocked.withdraw.mock.calls[1][1]).toBe(firstKey);
  });

  it('sends only selected backend enum values for optional tap details, once per visit', async () => {
    const mocked = mockServices();
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Add more details' }));
    await fireEvent.press(screen.getAllByRole('button', { name: 'Choose an answer' })[0]);
    await fireEvent.press(await screen.findByText('Not sure'));
    await fireEvent.press(screen.getByRole('button', { name: 'Send these details' }));

    await screen.findByText('Thank you. Your additional details were received.');
    expect(mocked.tap).toHaveBeenCalledTimes(1);
    expect(mocked.tap.mock.calls[0][0]).toBe(REPORT_ID);
    expect(mocked.tap.mock.calls[0][1]).toEqual({ crowd: 'unknown' });
    expect(mocked.tap.mock.calls[0][2]).toMatch(/^[0-9a-f-]{36}$/);
    expect(screen.queryByRole('button', { name: 'Add more details' })).toBeNull();
  });

  it('shows fixed action failures without surfacing server text', async () => {
    const mocked = mockServices();
    mocked.updateConsent.mockRejectedValue(new ApiError('server', 'private backend diagnostics', 503));
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Change identity sharing' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Confirm' }));

    expect(await screen.findByText("We couldn't update this choice. Please try again.")).toBeTruthy();
    expect(screen.queryByText('private backend diagnostics')).toBeNull();
  });

  it('clearly labels a demo-only action result', async () => {
    const mocked = mockServices();
    mocked.updateConsent.mockResolvedValue({
      mode: 'demo',
      label: 'DEMO ONLY',
      data: { consent_id: '00000000-0000-4000-8000-000000000303', replayed: false },
    });
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await fireEvent.press(screen.getByRole('button', { name: 'Change identity sharing' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Confirm' }));

    expect(await screen.findByText('DEMO ONLY: this was a sample report. No real report was sent or saved.')).toBeTruthy();
    expect(receiptSnapshot?.demo).toBe(true);
  });

  it('does not navigate back to the reporting form and logs no sensitive values', async () => {
    mockServices();
    const consoleSpies = (['debug', 'info', 'log', 'warn', 'error'] as const)
      .map((method) => jest.spyOn(console, method).mockImplementation(() => undefined));
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    await act(async () => { navigationRef.goBack(); });
    expect(navigationRef.getCurrentRoute()?.name).not.toBe('ReportDescribe');
    expect(navigationRef.getCurrentRoute()?.name).not.toBe('ReportReview');

    const output = consoleSpies.flatMap((spy) => spy.mock.calls).flat().join(' ');
    for (const sensitiveValue of [
      RAW_TEXT,
      REDACTED_TEXT,
      ENGLISH_TEXT,
      REPORT_ID,
      '00000000-0000-4000-8000-000000000101',
      'access-token-secret-value',
    ]) {
      expect(output).not.toContain(sensitiveValue);
    }
    consoleSpies.forEach((spy) => { spy.mockRestore(); });
  });

  it('keeps the existing SOS entry reachable from confirmation', async () => {
    mockServices();
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterConfirmation(navigationRef);

    expect(screen.getByText('Open SOS options')).toBeTruthy();
    expect(screen.getByLabelText('SOS emergency help')).toBeTruthy();
  });

  it('opens reporter guidance from the receipt support button', async () => {
    mockServices();
    jest.spyOn(global, 'fetch').mockResolvedValue({
      ok: true,
      json: async () => ({
        status: 'unavailable',
        language: 'en',
        resources: [],
        legal_passages: [],
        notice: { si: '', ta: '', en: '' },
        localized_notice: 'General information only; not legal advice.',
      }),
    } as unknown as Response);
    const navigationRef = createNavigationContainerRef<RootStackParamList>();
    await enterReview(navigationRef);
    await fireEvent.press(screen.getByRole('button', { name: 'Submit' }));
    await screen.findByText('Your report was received');

    await fireEvent.press(screen.getByRole('button', { name: 'Support' }));

    await waitFor(() => { expect(navigationRef.getCurrentRoute()?.name).toBe('ReportGuidance'); });
    expect(await screen.findByText(/No additional support or legal information/)).toBeTruthy();
  });
});
