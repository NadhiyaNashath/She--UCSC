import { fireEvent, render, screen, waitFor, act } from '@testing-library/react-native';
import { createNavigationContainerRef, NavigationContainer } from '@react-navigation/native';
import { I18nextProvider } from 'react-i18next';
import { PaperProvider } from 'react-native-paper';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { ReportStackParamList } from '../app/navigation/navigation.types';
import { useAuth } from '../features/account/authContext';
import { ReportNavigator } from '../features/reporting/ReportNavigator';
import { ReportDraftProvider, useReportingDraft } from '../features/reporting/reportDraft';
import type { ReportingDraft } from '../features/reporting/reportDraftState';
import { AppButton } from '../shared/components/AppButton';
import { ApiError } from '../services/api/ApiError';
import type {
  PreparationResponse,
  PrepareReportRequest,
  ReportReceipt,
} from '../services/contracts/reporting';
import i18n from '../i18n';
import { theme } from '../shared/theme/theme';
import { testServices } from './fakes/services';

jest.mock('../features/account/authContext', () => ({ useAuth: jest.fn() }));
jest.mock('expo-crypto', () => {
  let counter = 0;
  return {
    randomUUID: jest.fn(() => {
      counter += 1;
      return `00000000-0000-4000-8000-${counter.toString(16).padStart(12, '0')}`;
    }),
  };
});

const RAW_TEXT = 'Private report words that should not be shown here.';
const REDACTED_TEXT = 'Someone shared an experience.';
const ENGLISH_TEXT = 'A translated account.';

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

function preparation(request: PrepareReportRequest, overrides: Partial<PreparationResponse> = {}): PreparationResponse {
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
    ...overrides,
  };
}

function receipt(): ReportReceipt {
  return {
    report_id: '00000000-0000-4000-8000-000000000201',
    reference_code: 'SS-2026-0001',
    status: 'received',
    received_at: '2026-11-26T11:00:00Z',
    source_revision: 2,
    input_method: 'text',
    subject: 'me',
    country: 'lk',
    region: 'western',
    redacted_source_text: REDACTED_TEXT,
    english_text: ENGLISH_TEXT,
    language: 'si',
    language_source: 'detected',
    translation_status: 'translated',
    time: { period: 'unknown' },
    consent: {
      choice: 'anonymous',
      consent_notice_version: 'v1',
      notice_locale: 'en',
      decided_at: '2026-11-26T11:00:00Z',
    },
  };
}

let draftSnapshot: ReportingDraft | undefined;
const TRANSCRIPTION_ID = '00000000-0000-4000-8000-000000000204';

function DraftProbe() {
  const { draft, updateDraft } = useReportingDraft();
  draftSnapshot = draft;
  return (
    <>
      <AppButton mode="text" onPress={() => { updateDraft({ confirmedText: 'Changed while preparing.' }); }}>
        Change test draft
      </AppButton>
      <AppButton mode="text" onPress={() => { updateDraft({ inputMethod: 'voice' }); }}>
        Set test voice input
      </AppButton>
      <AppButton mode="text" onPress={() => { updateDraft({ inputMethod: 'voice', transcriptionId: TRANSCRIPTION_ID }); }}>
        Set test transcribed voice input
      </AppButton>
    </>
  );
}

function authValue(userId: string) {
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

function reviewTestTree(navigationRef: ReturnType<typeof createNavigationContainerRef<ReportStackParamList>>) {
  return (
    <I18nextProvider i18n={i18n}>
      <PaperProvider theme={theme}>
        <SafeAreaProvider>
          <ReportDraftProvider>
            <DraftProbe />
            <NavigationContainer ref={navigationRef}>
              <ReportNavigator />
            </NavigationContainer>
          </ReportDraftProvider>
        </SafeAreaProvider>
      </PaperProvider>
    </I18nextProvider>
  );
}

async function enterReview(waitUntilReady = true, inputMethod: 'text' | 'voice' | 'transcribed' = 'text') {
  const navigationRef = createNavigationContainerRef<ReportStackParamList>();
  const view = await render(reviewTestTree(navigationRef));
  await screen.findByLabelText('What happened?');
  await fireEvent.changeText(screen.getByLabelText('What happened?'), RAW_TEXT);
  await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
  await fireEvent.press(await screen.findByText('This happened to me'));
  await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
  await screen.findByText('When and where?');
  await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
  await screen.findByText('Consent title');
  if (inputMethod === 'voice') await fireEvent.press(screen.getByText('Set test voice input'));
  if (inputMethod === 'transcribed') await fireEvent.press(screen.getByText('Set test transcribed voice input'));
  await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
  await screen.findByText('Review and submit');
  if (waitUntilReady) await screen.findByText(REDACTED_TEXT);
  return { view, navigationRef };
}

function mockConsentNotice() {
  jest.spyOn(testServices.reports, 'getConsentNotice').mockResolvedValue({ mode: 'api', data: notice });
}

function mockPreparation() {
  return jest.spyOn(testServices.reports, 'prepareReport')
    .mockImplementation(async (request) => ({ mode: 'api', data: preparation(request) }));
}

describe('Review and submit report screen', () => {
  beforeEach(async () => {
    jest.clearAllMocks();
    draftSnapshot = undefined;
    await i18n.changeLanguage('en');
    jest.mocked(useAuth).mockReturnValue(authValue('reporter'));
    mockConsentNotice();
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it.each([
    ['morning', null, false],
    ['afternoon', null, false],
    ['evening', null, true],
    ['night', null, true],
    ['evening', '19:00', true],
    ['morning', '09:00', false],
    ['evening', '17:30', false],
  ] as const)('uses description time %s / %s to ask only for needed lighting', async (period, clock, lighting) => {
    jest.spyOn(testServices.reports, 'prepareReport').mockImplementation(async (request) => ({
      mode: 'api', data: preparation(request, {
        integrity_context: { status: 'assessed', period, clock_time: clock, street_lighting: null },
      }),
    }));
    const { view } = await enterReview();
    expect(screen.queryByText('Roughly when did this happen? (required)')).toBeNull();
    expect(Boolean(screen.queryByText('What was the street-light condition? (required)'))).toBe(lighting);
    view.unmount();
  });

  it('prepares on entry and shows only redacted text plus the labelled translation', async () => {
    const prepare = mockPreparation();
    const { view } = await enterReview();

    expect(await screen.findByText(REDACTED_TEXT)).toBeTruthy();
    expect(screen.queryByText('Check for names or numbers we may have missed. You can edit your text if anything is still visible.')).toBeNull();
    expect(screen.getByText('Machine translated')).toBeTruthy();
    expect(screen.getByText(ENGLISH_TEXT)).toBeTruthy();
    expect(screen.queryByText(RAW_TEXT)).toBeNull();
    expect(screen.getByText('Your name will not be shared.')).toBeTruthy();
    expect(prepare).toHaveBeenCalledTimes(1);
    expect(prepare.mock.calls[0][0]).toMatchObject({ country: 'lk', region: 'western' });
    expect(prepare.mock.calls[0][0].confirmed_text).toBe(RAW_TEXT);
    view.unmount();
  });

  it('hides the English text when translation was not needed', async () => {
    jest.spyOn(testServices.reports, 'prepareReport').mockImplementation(async (request) => ({
      mode: 'api',
      data: preparation(request, {
        redacted_source_text: REDACTED_TEXT,
        english_text: REDACTED_TEXT,
        language: 'en',
        translation_status: 'not_required',
      }),
    }));
    const { view } = await enterReview();

    expect(screen.getByText(REDACTED_TEXT)).toBeTruthy();
    expect(screen.queryByText('Machine translated')).toBeNull();
    view.unmount();
  });

  it('re-prepares after editing and ignores a stale result for an older revision', async () => {
    let resolveFirst!: (result: Awaited<ReturnType<typeof testServices.reports.prepareReport>>) => void;
    const prepare = jest.spyOn(testServices.reports, 'prepareReport').mockImplementation((request) => {
      if (prepare.mock.calls.length === 1) {
        return new Promise((resolve) => { resolveFirst = resolve; });
      }
      return Promise.resolve({
        mode: 'api',
        data: preparation(request, { redacted_source_text: 'Updated redacted experience.' }),
      });
    });
    const { view } = await enterReview(false);
    await waitFor(() => { expect(prepare).toHaveBeenCalledTimes(1); });

    await fireEvent.press(screen.getByText('Change test draft'));
    expect(await screen.findByText('Updated redacted experience.')).toBeTruthy();
    await act(async () => {
      resolveFirst({ mode: 'api', data: preparation(prepare.mock.calls[0][0]) });
    });

    expect(screen.getByText('Updated redacted experience.')).toBeTruthy();
    expect(prepare).toHaveBeenCalledTimes(2);
    expect(draftSnapshot?.preparedResult).toBeDefined();
    expect(draftSnapshot?.sourceRevision).toBe(3);
    view.unmount();
  });

  it('clears and prepares again after editing text in Describe', async () => {
    const prepare = jest.spyOn(testServices.reports, 'prepareReport').mockImplementation(async (request) => ({
      mode: 'api',
      data: preparation(request, {
        redacted_source_text: request.source_revision === 2 ? REDACTED_TEXT : 'The revised redacted experience.',
      }),
    }));
    const { view } = await enterReview();

    await fireEvent.press(screen.getByRole('button', { name: 'Edit my text' }));
    const describe = await screen.findByLabelText('What happened?');
    await fireEvent.changeText(describe, 'A revised private report.');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('Who was affected?');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('When and where?');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('Consent title');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));

    expect(await screen.findByText('The revised redacted experience.')).toBeTruthy();
    expect(prepare).toHaveBeenCalledTimes(2);
    expect(prepare.mock.calls[1][0].confirmed_text).toBe('A revised private report.');
    expect(draftSnapshot?.sourceRevision).toBe(3);
    view.unmount();
  });

  it.each([
    [new ApiError('network', 'private network details'), "We couldn't connect. Please try again."],
    [new ApiError('rate-limit', 'private limit details'), 'We need a little more time before trying again. Please try again shortly.'],
    [new ApiError('validation', 'private validation details'), 'Some details need attention. You can edit your report and try again.'],
    [new ApiError('server', 'private processing details', 503), "We couldn't prepare your report safely. Please try again."],
  ])('shows a fixed, safe prepare error for %s', async (error, message) => {
    jest.spyOn(testServices.reports, 'prepareReport').mockRejectedValue(error);
    const { view } = await enterReview(false);
    expect(await screen.findByText(message)).toBeTruthy();
    expect(screen.queryByText(error.message)).toBeNull();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Edit my text' })).toBeTruthy();
    view.unmount();
  });

  it('blocks voice preparation consistently when no transcription ID is available', async () => {
    const prepare = jest.spyOn(testServices.reports, 'prepareReport');
    const { view } = await enterReview(false, 'voice');

    expect(await screen.findByText('Please record your voice again, or type your report.')).toBeTruthy();
    expect(prepare).not.toHaveBeenCalled();
    view.unmount();
  });

  it('prepares voice input with its transcription id', async () => {
    const prepare = mockPreparation();
    const { view } = await enterReview(true, 'transcribed');

    expect(prepare).toHaveBeenCalledTimes(1);
    expect(prepare.mock.calls[0][0]).toMatchObject({ input_method: 'voice', transcription_id: TRANSCRIPTION_ID });
    view.unmount();
  });

  it('never sends a transcription id with typed text', async () => {
    const prepare = mockPreparation();
    const { view } = await enterReview();

    expect(prepare.mock.calls[0][0].input_method).toBe('text');
    expect(prepare.mock.calls[0][0]).not.toHaveProperty('transcription_id');
    view.unmount();
  });

  it('shows safe field and error-type diagnostics inline for a 422 response', async () => {
    jest.spyOn(testServices.reports, 'prepareReport').mockRejectedValue(new ApiError(
      'validation',
      'Check the submitted information.',
      422,
      undefined,
      undefined,
      false,
      [{ field: 'confirmed_text', type: 'string_too_long' }],
    ));
    const { view } = await enterReview(false);

    expect(await screen.findByText('Validation details (HTTP 422): confirmed_text: string_too_long')).toBeTruthy();
    view.unmount();
  });

  it('shows the safe backend error code when a 422 uses the reporting error envelope', async () => {
    jest.spyOn(testServices.reports, 'prepareReport').mockRejectedValue(
      new ApiError('validation', 'private server response', 422, {
        code: 'VALIDATION_FAILED',
        message_key: 'reporting.errors.validation',
        retryable: false,
      }),
    );
    const { view } = await enterReview(false);

    expect(await screen.findByText('Server validation code: VALIDATION_FAILED')).toBeTruthy();
    expect(screen.queryByText('private server response')).toBeNull();
    view.unmount();
  });

  it('shows a plain 422 message when neither safe fields nor a code are present', async () => {
    jest.spyOn(testServices.reports, 'prepareReport').mockRejectedValue(
      new ApiError('validation', 'private server response', 422),
    );
    const { view } = await enterReview(false);

    expect(await screen.findByText('The server rejected this request (HTTP 422); no field details were returned.')).toBeTruthy();
    expect(screen.queryByText('private server response')).toBeNull();
    view.unmount();
  });

  it.each(['network', 'timeout'] as const)(
    'reuses the create key after an uncertain %s result and accepts a replay response',
    async (failureKind) => {
      mockPreparation();
      const create = jest.spyOn(testServices.reports, 'createReport')
        .mockRejectedValueOnce(new ApiError(failureKind, 'private response', undefined, undefined, undefined, true))
        .mockResolvedValueOnce({ mode: 'api', data: receipt() });
      const { view, navigationRef } = await enterReview();
      expect(draftSnapshot).toMatchObject({
        subject: 'me',
        consentNoticeVersion: 'v1',
        consentNoticeLocale: 'en',
        preparedResult: expect.anything(),
      });

      const submitButton = screen.getByRole('button', { name: 'Submit' });
      expect(submitButton.props.accessibilityState?.disabled).toBe(false);
      await fireEvent.press(submitButton);
      expect(create).toHaveBeenCalledTimes(1);
      expect(await screen.findByText('We are not sure your report was sent. Try again to send it safely.')).toBeTruthy();
      expect(draftSnapshot?.createAttemptStatus).toBe('uncertain');
      expect(draftSnapshot?.idempotencyKey).toBe(create.mock.calls[0][1]);
      await fireEvent.press(screen.getByRole('button', { name: 'Submit' }));

      expect(await screen.findByText('Reference code: SS-2026-0001')).toBeTruthy();
      expect(navigationRef.getCurrentRoute()?.name).toBe('ReportSubmitted');
      expect(screen.getByText('Received')).toBeTruthy();
      expect(screen.queryByText(receipt().report_id)).toBeNull();
      expect(screen.queryByText(RAW_TEXT)).toBeNull();
      expect(create).toHaveBeenCalledTimes(2);
      expect(create.mock.calls[0][1]).toMatch(/^[0-9a-f-]{36}$/);
      expect(create.mock.calls[1][1]).toBe(create.mock.calls[0][1]);
      await waitFor(() => { expect(draftSnapshot?.confirmedText).toBe(''); });
      expect(draftSnapshot?.preparedResult).toBeUndefined();
      view.unmount();
    },
  );

  it('re-prepares an expired result before creating the report', async () => {
    let preparationCount = 0;
    const prepare = jest.spyOn(testServices.reports, 'prepareReport').mockImplementation(async (request) => {
      preparationCount += 1;
      const shortExpiry = preparationCount === 1;
      const result = preparation(request, {
        preparation_id: shortExpiry
          ? '00000000-0000-4000-8000-000000000301'
          : '00000000-0000-4000-8000-000000000302',
        expires_at: new Date(Date.now() + (shortExpiry ? 1_000 : 30 * 60_000)).toISOString(),
      });
      return { mode: 'api', data: result };
    });
    const create = jest.spyOn(testServices.reports, 'createReport')
      .mockResolvedValue({ mode: 'api', data: receipt() });
    const { view } = await enterReview();

    await waitFor(() => { expect(prepare).toHaveBeenCalledTimes(2); }, { timeout: 4_000 });
    await fireEvent.press(screen.getByRole('button', { name: 'Submit' }));
    await screen.findByText('Reference code: SS-2026-0001');
    expect(create.mock.calls[0][0].preparation_id).toBe('00000000-0000-4000-8000-000000000302');
    view.unmount();
  });

  it('ignores a create result after the signed-in account changes', async () => {
    mockPreparation();
    let resolveCreate!: (result: Awaited<ReturnType<typeof testServices.reports.createReport>>) => void;
    const create = jest.spyOn(testServices.reports, 'createReport').mockReturnValue(
      new Promise((resolve) => { resolveCreate = resolve; }),
    );
    const navigationRef = createNavigationContainerRef<ReportStackParamList>();
    const view = await render(reviewTestTree(navigationRef));
    await screen.findByLabelText('What happened?');
    await fireEvent.changeText(screen.getByLabelText('What happened?'), RAW_TEXT);
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await fireEvent.press(await screen.findByText('This happened to me'));
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('When and where?');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('Consent title');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText(REDACTED_TEXT);

    await fireEvent.press(screen.getByRole('button', { name: 'Submit' }));
    expect(create).toHaveBeenCalledTimes(1);
    jest.mocked(useAuth).mockReturnValue(authValue('reporter-b'));
    await view.rerender(reviewTestTree(navigationRef));
    await act(async () => {
      resolveCreate({ mode: 'api', data: receipt() });
    });

    expect(navigationRef.getCurrentRoute()?.name).toBe('ReportReview');
    expect(screen.queryByText('Reference code: SS-2026-0001')).toBeNull();
    expect(draftSnapshot?.confirmedText).toBe('');
    view.unmount();
  });

  it('guards a double tap and shows only a minimal demo confirmation after success', async () => {
    mockPreparation();
    let resolveCreate!: (result: Awaited<ReturnType<typeof testServices.reports.createReport>>) => void;
    const create = jest.spyOn(testServices.reports, 'createReport').mockReturnValue(
      new Promise((resolve) => { resolveCreate = resolve; }),
    );
    const { view } = await enterReview();

    const submit = screen.getByRole('button', { name: 'Submit' });
    await fireEvent.press(submit);
    await fireEvent.press(submit);
    expect(create).toHaveBeenCalledTimes(1);
    await act(async () => {
      resolveCreate({ mode: 'demo', label: 'DEMO ONLY', data: receipt() });
    });

    expect(create.mock.calls[0][0]).toMatchObject({ country: 'lk', region: 'western' });
    expect(await screen.findByText('DEMO ONLY: this was a sample report. No real report was sent or saved.')).toBeTruthy();
    expect(screen.getByText('Reference code: SS-2026-0001')).toBeTruthy();
    expect(screen.queryByText(RAW_TEXT)).toBeNull();
    expect(screen.queryByText(ENGLISH_TEXT)).toBeNull();
    view.unmount();
  });

  it('does not send report content, redacted text, ids, or tokens to console output', async () => {
    mockPreparation();
    const create = jest.spyOn(testServices.reports, 'createReport').mockResolvedValue({ mode: 'api', data: receipt() });
    const consoleSpies = (['debug', 'info', 'log', 'warn', 'error'] as const)
      .map((method) => jest.spyOn(console, method).mockImplementation(() => undefined));
    const { view } = await enterReview();

    await fireEvent.press(screen.getByRole('button', { name: 'Submit' }));
    await screen.findByText('Reference code: SS-2026-0001');
    const output = consoleSpies.flatMap((spy) => spy.mock.calls).flat().join(' ');
    for (const sensitiveValue of [
      RAW_TEXT,
      REDACTED_TEXT,
      ENGLISH_TEXT,
      '00000000-0000-4000-8000-000000000201',
      create.mock.calls[0]?.[1] ?? '',
    ]) {
      if (sensitiveValue) expect(output).not.toContain(sensitiveValue);
    }

    consoleSpies.forEach((spy) => { spy.mockRestore(); });
    view.unmount();
  });
});
