import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { type NativeStackScreenProps } from '@react-navigation/native-stack';
import * as ExpoAudio from 'expo-audio';
import { I18nextProvider } from 'react-i18next';
import { AppState, type AppStateStatus } from 'react-native';
import { PaperProvider, Text } from 'react-native-paper';

import type { ReportStackParamList } from '../app/navigation/navigation.types';
import { env } from '../config/env';
import { useAuth } from '../features/account/authContext';
import { ReportDraftProvider, useReportingDraft } from '../features/reporting/reportDraft';
import { ReportDescribeScreen } from '../features/reporting/screens/ReportDescribeScreen';
import i18n from '../i18n';
import { ApiError } from '../services/api/ApiError';
import { transcribeVoice } from '../services/api/reporting';
import { getSupabaseClient } from '../services/auth/supabaseClient';
import { testServices } from './fakes/services';
import { theme } from '../shared/theme/theme';

jest.mock('../features/account/authContext', () => ({ useAuth: jest.fn() }));
jest.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: jest.fn() }));
jest.mock('expo-crypto', () => {
  let counter = 0;
  return {
    randomUUID: jest.fn(() => {
      counter += 1;
      return `00000000-0000-4000-8000-${counter.toString(16).padStart(12, '0')}`;
    }),
  };
});

// Fictional audio and text only.
const TRANSCRIPTION_ID = '00000000-0000-4000-8000-000000000301';
const TRANSCRIPT = 'Fictional transcript of a fictional incident.';
const OWNER = '11111111-1111-4111-8111-111111111111';
const voiceTest = (ExpoAudio as unknown as {
  __voiceTest: { onBuffer?: (buffer: unknown) => void; stream: Record<string, jest.Mock> };
}).__voiceTest;

function pcmBuffer(bytes: number, sampleRate = 16_000) {
  return { data: new Uint8Array(bytes).fill(7).buffer, sampleRate, channels: 1, timestamp: 0 };
}

function transcription(needsReview = false) {
  return {
    mode: 'api' as const,
    data: {
      transcription_id: TRANSCRIPTION_ID,
      transcript: TRANSCRIPT,
      segments: [{ start_seconds: 0, end_seconds: 2, avg_logprob: -0.1, no_speech_prob: 0.01, needs_review: needsReview }],
    },
  };
}

type DescribeProps = NativeStackScreenProps<ReportStackParamList, 'ReportDescribe'>;

function DraftProbe() {
  const { draft } = useReportingDraft();
  return <Text testID="draft">{`${draft.inputMethod}|${draft.transcriptionId ?? ''}|${draft.confirmedText}`}</Text>;
}

async function renderDescribe() {
  const navigation = {
    navigate: jest.fn(),
    getParent: () => ({ getParent: () => ({ navigate: jest.fn() }) }),
  } as unknown as DescribeProps['navigation'];
  const route = { key: 'voice-test', name: 'ReportDescribe', params: undefined } as DescribeProps['route'];
  const queryClient = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const view = await render(
    <QueryClientProvider client={queryClient}>
      <I18nextProvider i18n={i18n}>
        <PaperProvider theme={theme}>
          <ReportDraftProvider>
            <ReportDescribeScreen navigation={navigation} route={route} />
            <DraftProbe />
          </ReportDraftProvider>
        </PaperProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  return { view, queryClient };
}

async function startRecording() {
  await fireEvent.press(screen.getByText('Speak instead'));
  await fireEvent.press(await screen.findByText('Start'));
  await screen.findByText('Stop and transcribe');
}

async function push(buffer: ReturnType<typeof pcmBuffer>) {
  await act(async () => { voiceTest.onBuffer?.(buffer); });
}

describe('voice input', () => {
  beforeEach(async () => {
    jest.clearAllMocks();
    await i18n.changeLanguage('en');
    jest.mocked(useAuth).mockReturnValue({
      user: { id: 'reporter', name: 'Reporter', email: '' },
    } as ReturnType<typeof useAuth>);
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('uploads one in-memory recording once, inserts the transcript as voice input and wipes the audio', async () => {
    const transcribe = jest.spyOn(testServices.reports, 'transcribeVoice').mockResolvedValue(transcription());
    const { queryClient } = await renderDescribe();

    await startRecording();
    await push(pcmBuffer(8));
    await push(pcmBuffer(8));
    await fireEvent.press(screen.getByText('Stop and transcribe'));

    expect(await screen.findByTestId('draft')).toHaveProp('children', `voice|${TRANSCRIPTION_ID}|${TRANSCRIPT}`);
    expect(transcribe).toHaveBeenCalledTimes(1);
    const [request] = transcribe.mock.calls[0];
    expect(request.sampleRateHz).toBe(16_000);
    expect(request.voiceLanguage).toBe('en');
    expect(request.pcm.byteLength).toBe(16);
    expect(new Uint8Array(request.pcm).every((byte) => byte === 0)).toBe(true);
    expect(voiceTest.stream.startFileRecordingAsync).not.toHaveBeenCalled();
    expect(screen.getByText(/Voice transcripts can contain mistakes/)).toBeTruthy();
    queryClient.clear();
  });

  it('sends the chosen spoken language and asks for a check when part of the transcript is unclear', async () => {
    const transcribe = jest.spyOn(testServices.reports, 'transcribeVoice').mockResolvedValue(transcription(true));
    const { queryClient } = await renderDescribe();

    await fireEvent.press(screen.getByText('Speak instead'));
    await fireEvent.press(await screen.findByRole('radio', { name: 'Sinhala' }));
    await fireEvent.press(screen.getByText('Start'));
    await screen.findByText('Stop and transcribe');
    await push(pcmBuffer(8));
    await fireEvent.press(screen.getByText('Stop and transcribe'));

    expect(await screen.findByText(/Some parts may be wrong/)).toBeTruthy();
    expect(transcribe.mock.calls[0][0].voiceLanguage).toBe('si');
    queryClient.clear();
  });

  it('stops by itself at 55 seconds and sends no more than 55 seconds of audio', async () => {
    const transcribe = jest.spyOn(testServices.reports, 'transcribeVoice').mockResolvedValue(transcription());
    const { queryClient } = await renderDescribe();

    await startRecording();
    await push(pcmBuffer(56 * 16_000 * 2));

    expect(await screen.findByTestId('draft')).toHaveProp('children', `voice|${TRANSCRIPTION_ID}|${TRANSCRIPT}`);
    expect(transcribe).toHaveBeenCalledTimes(1);
    expect(transcribe.mock.calls[0][0].pcm.byteLength).toBe(55 * 16_000 * 2);
    queryClient.clear();
  });

  it('shows a way to type instead when microphone access is refused, and sends nothing', async () => {
    jest.mocked(ExpoAudio.requestRecordingPermissionsAsync).mockResolvedValueOnce(
      { granted: false, status: 'denied' } as Awaited<ReturnType<typeof ExpoAudio.requestRecordingPermissionsAsync>>,
    );
    const transcribe = jest.spyOn(testServices.reports, 'transcribeVoice');
    const { queryClient } = await renderDescribe();

    await fireEvent.press(screen.getByText('Speak instead'));
    await fireEvent.press(await screen.findByText('Start'));

    expect(await screen.findByText(/Microphone access is off/)).toBeTruthy();
    expect(voiceTest.stream.start).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByText('Type instead'));
    expect(transcribe).not.toHaveBeenCalled();
    expect(screen.getByTestId('draft')).toHaveProp('children', 'text||');
    queryClient.clear();
  });

  it('discards the recording when cancelled, and sends nothing', async () => {
    const transcribe = jest.spyOn(testServices.reports, 'transcribeVoice');
    const { queryClient } = await renderDescribe();

    await startRecording();
    await push(pcmBuffer(8));
    await fireEvent.press(screen.getByText('Cancel'));

    expect(voiceTest.stream.stop).toHaveBeenCalled();
    expect(transcribe).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('drops the recording when the app leaves the foreground', async () => {
    const listeners: ((state: AppStateStatus) => void)[] = [];
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, listener) => {
      listeners.push(listener as (state: AppStateStatus) => void);
      return { remove: jest.fn() } as unknown as ReturnType<typeof AppState.addEventListener>;
    });
    const transcribe = jest.spyOn(testServices.reports, 'transcribeVoice');
    const { queryClient } = await renderDescribe();

    await startRecording();
    await push(pcmBuffer(8));
    await act(async () => { listeners.forEach((listener) => { listener('background'); }); });

    expect(await screen.findByText(/Recording stopped because you left the app/)).toBeTruthy();
    expect(voiceTest.stream.stop).toHaveBeenCalled();
    expect(transcribe).not.toHaveBeenCalled();
    queryClient.clear();
  });

  it('explains a recording with no speech', async () => {
    jest.spyOn(testServices.reports, 'transcribeVoice').mockRejectedValue(new ApiError(
      'validation', 'No speech.', 422,
      { code: 'NO_SPEECH', message_key: 'reporting.errors.validation', retryable: false },
    ));
    const { queryClient } = await renderDescribe();

    await startRecording();
    await push(pcmBuffer(8));
    await fireEvent.press(screen.getByText('Stop and transcribe'));

    expect(await screen.findByText(/We didn't hear any speech/)).toBeTruthy();
    expect(screen.getByTestId('draft')).toHaveProp('children', 'text||');
    queryClient.clear();
  });

  it('clearing a transcript and typing makes it typed text without a transcription id', async () => {
    jest.spyOn(testServices.reports, 'transcribeVoice').mockResolvedValue(transcription());
    const { queryClient } = await renderDescribe();

    await startRecording();
    await push(pcmBuffer(8));
    await fireEvent.press(screen.getByText('Stop and transcribe'));
    await screen.findByText(/Voice transcripts can contain mistakes/);

    const input = screen.getByLabelText('What happened?');
    await fireEvent.changeText(input, `${TRANSCRIPT} Edited.`);
    expect(screen.getByTestId('draft')).toHaveProp('children', `voice|${TRANSCRIPTION_ID}|${TRANSCRIPT} Edited.`);
    await fireEvent.changeText(input, '');
    await fireEvent.changeText(input, 'Typed instead.');
    expect(screen.getByTestId('draft')).toHaveProp('children', 'text||Typed instead.');
    queryClient.clear();
  });
});

describe('transcription API adapter', () => {
  const originalEnvironment = { ...env };

  beforeEach(() => {
    env.apiBaseUrl = 'https://reports.example.invalid';
    env.apiPrefix = '';
    const session = { user: { id: OWNER }, access_token: 'test-user-access', refresh_token: 'refresh',
      expires_at: Math.floor(Date.now() / 1000) + 3600 };
    jest.mocked(getSupabaseClient).mockReturnValue({
      auth: { getSession: jest.fn(async () => ({ data: { session }, error: null })) },
    } as unknown as ReturnType<typeof getSupabaseClient>);
  });

  afterEach(() => {
    Object.assign(env, originalEnvironment);
    jest.restoreAllMocks();
  });

  it('posts raw PCM once with the sample rate and spoken language headers', async () => {
    const body = transcription().data;
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValueOnce({
      ok: true, status: 200, headers: new Headers(), text: jest.fn(async () => JSON.stringify(body)),
    } as unknown as Response);
    const pcm = new Uint8Array(32).buffer;

    await expect(transcribeVoice(pcm, 16_000, 'ta', undefined, OWNER)).resolves.toEqual(body);

    expect(fetch).toHaveBeenCalledTimes(1);
    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe('https://reports.example.invalid/reports/transcribe');
    expect(options?.method).toBe('POST');
    expect(options?.body).toBe(pcm);
    const headers = options?.headers as Headers;
    expect(headers.get('Content-Type')).toBe('application/octet-stream');
    expect(headers.get('X-Sample-Rate-Hz')).toBe('16000');
    expect(headers.get('X-Voice-Language')).toBe('ta');
    expect(headers.get('Authorization')).toBe('Bearer test-user-access');
  });

  it('refuses empty, odd-length, too-long or wrongly sampled audio before any request', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    await expect(transcribeVoice(new ArrayBuffer(0), 16_000, 'en')).rejects.toMatchObject({ kind: 'validation' });
    await expect(transcribeVoice(new ArrayBuffer(3), 16_000, 'en')).rejects.toMatchObject({ kind: 'validation' });
    await expect(transcribeVoice(new ArrayBuffer(4), 7_999, 'en')).rejects.toMatchObject({ kind: 'validation' });
    await expect(transcribeVoice(new ArrayBuffer(56 * 8_000 * 2), 8_000, 'en'))
      .rejects.toMatchObject({ kind: 'payload-too-large' });
    expect(fetch).not.toHaveBeenCalled();
  });
});
