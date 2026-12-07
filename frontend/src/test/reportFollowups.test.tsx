import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { I18nextProvider } from 'react-i18next';
import { PaperProvider } from 'react-native-paper';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { useAuth } from '../features/account/authContext';
import { FOLLOWUP_MAX_POLLS, FOLLOWUP_POLL_MS, ReportFollowupsScreen } from '../features/reporting/screens/ReportFollowupsScreen';
import i18n from '../i18n';
import { ApiError } from '../services/api/ApiError';
import {
  followupAnswerRequestSchema, followupStateSchema, type FollowupState,
} from '../services/contracts/reporting';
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

const REPORT = '00000000-0000-4000-8000-0000000000a1';
const SET = '00000000-0000-4000-8000-0000000000a2';
const Q1 = '00000000-0000-4000-8000-0000000000a3';
const Q2 = '00000000-0000-4000-8000-0000000000a4';
const goBack = jest.fn();
const navigation = { goBack } as never;
const route = { key: 'followups', name: 'ReportFollowups', params: { reportId: REPORT } } as const;

const ready: FollowupState = {
  report_id: REPORT, state: 'ready', rounds_used: 0, round: 1, question_set_id: SET,
  questions: [
    { question_id: Q1, language: 'en', answer_type: 'single_choice', skippable: true,
      prompt: 'Roughly what time of day did it happen?',
      options: [{ option_id: 'o1', label: 'Morning' }, { option_id: 'o4', label: 'Night' },
        { option_id: 'not_sure', label: 'Not sure' }] },
    { question_id: Q2, language: 'en', answer_type: 'single_choice', skippable: true,
      prompt: 'Was anyone else around?',
      options: [{ option_id: 'o1', label: 'Yes, someone saw it' }, { option_id: 'not_sure', label: 'Not sure' }] },
  ],
};
const state = (data: FollowupState) => ({ mode: 'api' as const, data });
const reportError = (code: string) => new ApiError('conflict', 'Conflict', 409, {
  code, message_key: 'reporting.errors.conflict', retryable: false,
} as never);

let load: jest.SpyInstance;
let answer: jest.SpyInstance;

function content() {
  return <I18nextProvider i18n={i18n}><PaperProvider theme={theme}><SafeAreaProvider>
    <ReportFollowupsScreen navigation={navigation} route={route} />
  </SafeAreaProvider></PaperProvider></I18nextProvider>;
}

beforeEach(async () => {
  await i18n.changeLanguage('en');
  jest.mocked(useAuth).mockReturnValue({
    user: { id: 'owner-a', name: 'Fictional user', email: 'fictional@example.invalid' },
    status: 'ready', error: null, requestLogin: jest.fn(), logIn: jest.fn(), signUp: jest.fn(), verifyEmail: jest.fn(), resendEmailCode: jest.fn(), logOut: jest.fn(),
  });
  load = jest.spyOn(testServices.reports, 'getReportFollowups');
  answer = jest.spyOn(testServices.reports, 'answerReportFollowups');
  goBack.mockClear();
});
afterEach(() => { load.mockRestore(); answer.mockRestore(); jest.useRealTimers(); });

it('sends only the chosen options, with one idempotency key that a retry reuses', async () => {
  load.mockResolvedValue(state(ready));
  answer.mockRejectedValueOnce(new ApiError('network', 'Offline'))
    .mockResolvedValueOnce({ mode: 'api', data: { addition_id: SET, created: true, kind: 'followup_answers' } });
  await render(content());
  expect(await screen.findByText('Roughly what time of day did it happen?')).toBeTruthy();
  await fireEvent.press(screen.getByRole('radio', { name: 'Night' }));
  await fireEvent.press(screen.getByText('Send answers'));

  expect(await screen.findByText('Your answers were not sent. Please try again.')).toBeTruthy();
  await fireEvent.press(screen.getByText('Send answers'));
  expect(await screen.findByText('Thank you. Your answers have been added to your report.')).toBeTruthy();

  expect(answer).toHaveBeenCalledTimes(2);
  const [[, first, firstKey], [, second, secondKey]] = answer.mock.calls;
  expect(first).toEqual({ question_set_id: SET, round: 1, skip_round: false, answers: [{ question_id: Q1, option_id: 'o4' }] });
  expect(second).toEqual(first);
  expect(secondKey).toBe(firstKey);
});

it('cannot send without an answer, and a skip sends no answers under its own key', async () => {
  load.mockResolvedValue(state(ready));
  answer.mockResolvedValue({ mode: 'api', data: { addition_id: SET, created: true, kind: 'followup_skipped' } });
  await render(content());
  await screen.findByText('Was anyone else around?');
  await fireEvent.press(screen.getByText('Send answers'));
  expect(answer).not.toHaveBeenCalled();

  await fireEvent.press(screen.getByText('Skip these questions'));
  expect(await screen.findByText('No problem. Your report stays as it is.')).toBeTruthy();
  expect(answer.mock.calls[0][1]).toEqual({ question_set_id: SET, round: 1, skip_round: true, answers: [] });
});

it('waits while the questions are being prepared, then shows them', async () => {
  jest.useFakeTimers();
  load.mockResolvedValueOnce(state({ report_id: REPORT, state: 'pending', rounds_used: 0, questions: [] }))
    .mockResolvedValueOnce(state(ready));
  await render(content());
  expect(await screen.findByText('Preparing questions about your report…')).toBeTruthy();
  await act(async () => { jest.advanceTimersByTime(FOLLOWUP_POLL_MS); });
  expect(await screen.findByText('Roughly what time of day did it happen?')).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(2);
});

it('stops polling after the limit and offers to try again', async () => {
  jest.useFakeTimers();
  load.mockResolvedValue(state({ report_id: REPORT, state: 'pending', rounds_used: 0, questions: [] }));
  await render(content());
  for (let poll = 0; poll < FOLLOWUP_MAX_POLLS; poll += 1) {
    await act(async () => { jest.advanceTimersByTime(FOLLOWUP_POLL_MS); });
  }
  expect(await screen.findByText('Your questions are not ready yet. Please check again in a few minutes.')).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(FOLLOWUP_MAX_POLLS + 1);
});

it.each([
  ['complete', 'Your report covers everything, so no follow-up questions are needed.'],
  ['unavailable', 'Questions are not available for this report.'],
] as const)('shows the %s state', async (status, text) => {
  load.mockResolvedValue(state({ report_id: REPORT, state: status, rounds_used: 0, questions: [] }));
  await render(content());
  expect(await screen.findByText(text)).toBeTruthy();
  await fireEvent.press(screen.getByText('Done'));
  expect(goBack).toHaveBeenCalled();
});

it('reloads when the questions were closed elsewhere', async () => {
  load.mockResolvedValueOnce(state(ready))
    .mockResolvedValueOnce(state({ report_id: REPORT, state: 'complete', rounds_used: 1, questions: [] }));
  answer.mockRejectedValueOnce(reportError('FOLLOWUP_ROUND_CLOSED'));
  await render(content());
  await screen.findByText('Roughly what time of day did it happen?');
  await fireEvent.press(screen.getByRole('radio', { name: 'Morning' }));
  await fireEvent.press(screen.getByText('Send answers'));
  expect(await screen.findByText('Your report covers everything, so no follow-up questions are needed.')).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(2);
});

it('goes back from the arrow, which has no visible text', async () => {
  load.mockResolvedValue(state(ready));
  await render(content());
  await screen.findByText('Was anyone else around?');
  expect(screen.queryByText('Back')).toBeNull();
  await fireEvent.press(screen.getByLabelText('Back'));
  expect(goBack).toHaveBeenCalled();
});

it('offers a retry when the questions cannot be loaded', async () => {
  load.mockRejectedValueOnce(new ApiError('network', 'Offline')).mockResolvedValueOnce(state(ready));
  await render(content());
  expect(await screen.findByText('Unable to load the questions. Please try again.')).toBeTruthy();
  await fireEvent.press(screen.getByText('Try again'));
  await waitFor(() => { expect(screen.getByText('Was anyone else around?')).toBeTruthy(); });
});

describe('follow-up contracts', () => {
  it('only a ready state carries questions', () => {
    expect(followupStateSchema.safeParse(ready).success).toBe(true);
    expect(followupStateSchema.safeParse({ ...ready, state: 'complete' }).success).toBe(false);
    expect(followupStateSchema.safeParse({ report_id: REPORT, state: 'ready', rounds_used: 0, questions: [] }).success)
      .toBe(false);
  });

  it('answers are choices only, and a skip has none', () => {
    const base = { question_set_id: SET, round: 1 };
    expect(followupAnswerRequestSchema.safeParse({ ...base, skip_round: false,
      answers: [{ question_id: Q1, option_id: 'o1' }] }).success).toBe(true);
    expect(followupAnswerRequestSchema.safeParse({ ...base, skip_round: false,
      answers: [{ question_id: Q1, text: 'Typed text' }] }).success).toBe(false);
    expect(followupAnswerRequestSchema.safeParse({ ...base, skip_round: true,
      answers: [{ question_id: Q1, option_id: 'o1' }] }).success).toBe(false);
    expect(followupAnswerRequestSchema.safeParse({ ...base, skip_round: false, answers: [] }).success).toBe(false);
  });
});
