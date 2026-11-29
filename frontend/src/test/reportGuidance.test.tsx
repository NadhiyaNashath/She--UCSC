import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { I18nextProvider } from 'react-i18next';
import { PaperProvider } from 'react-native-paper';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { ReportStackParamList } from '../app/navigation/navigation.types';
import { ReportGuidanceScreen } from '../features/reporting/screens/ReportGuidanceScreen';
import { getReportGuidance } from '../services/api/reporting';
import type { ReportGuidanceResponse } from '../services/contracts/reporting';
import i18n from '../i18n';
import { theme } from '../shared/theme/theme';

jest.mock('../services/api/reporting', () => ({
  getReportGuidance: jest.fn(),
}));

const REPORT_ID = '00000000-0000-4000-8000-000000000201';
const Stack = createNativeStackNavigator<ReportStackParamList>();

const notice = {
  si: 'මෙය සාමාන්‍ය තොරතුරු පමණක් වන අතර නීති උපදෙස් නොවේ.',
  ta: 'இது பொதுவான தகவல் மட்டுமே; சட்ட ஆலோசனை அல்ல.',
  en: 'General information only; not legal advice.',
};

function readyBody(overrides: Partial<ReportGuidanceResponse> = {}): ReportGuidanceResponse {
  return {
    status: 'ready',
    reason_codes: [],
    language: 'en',
    resources: [{
      resource_id: '00000000-0000-4000-8000-000000000503',
      category: 'helpline',
      display_name: 'Fictional Helpline',
      display_language: 'en',
      contact_details: {
        phones: ['0110000000'],
        emails: [],
        websites: ['https://example.invalid/support'],
        addresses: {},
      },
      hours: '24/7',
      hours_language: 'en',
      source_url: 'https://example.invalid/support',
    }],
    legal_passages: [{
      source_id: '00000000-0000-4000-8000-000000000504',
      chunk_id: '00000000-0000-4000-8000-000000000505',
      title: 'Fictional legal source',
      citation: 'Fixture Act, Section 1',
      source_url: 'https://example.invalid/legal',
      language: 'en',
      version: '1.0',
      verified_at: '2026-01-01T00:00:00Z',
      passage: 'Fictional verified passage.',
      relevance_score: 1.0,
      demo: true,
    }],
    notice,
    localized_notice: notice.en,
    ...overrides,
  };
}

function unavailableBody(): ReportGuidanceResponse {
  return {
    status: 'unavailable',
    reason_codes: [],
    language: 'en',
    resources: [],
    legal_passages: [],
    notice,
    localized_notice: notice.en,
  };
}

function pendingBody(): ReportGuidanceResponse {
  return { ...unavailableBody(), status: 'pending' };
}

function lookupFailedBody(): ReportGuidanceResponse {
  return {
    ...readyBody(),
    status: 'lookup_failed',
    reason_codes: ['legal_lookup_failed'],
  };
}

function emptyReadyBody(): ReportGuidanceResponse {
  return readyBody({ resources: [], legal_passages: [], localized_notice: null });
}

function GuidanceHarness() {
  return (
    <Stack.Navigator>
      <Stack.Screen
        name="ReportGuidance"
        component={ReportGuidanceScreen}
        initialParams={{ reportId: REPORT_ID }}
      />
    </Stack.Navigator>
  );
}

async function renderGuidance() {
  return render(
    <I18nextProvider i18n={i18n}>
      <PaperProvider theme={theme}>
        <SafeAreaProvider>
          <NavigationContainer>
            <GuidanceHarness />
          </NavigationContainer>
        </SafeAreaProvider>
      </PaperProvider>
    </I18nextProvider>,
  );
}

describe('Report guidance screen', () => {
  beforeEach(async () => {
    jest.clearAllMocks();
    jest.mocked(getReportGuidance).mockReset();
    await i18n.changeLanguage('en');
  });

  afterEach(() => {
    jest.useRealTimers();
    jest.restoreAllMocks();
  });

  it('shows support resources, legal passages, the DEMO badge and the localized notice when ready', async () => {
    jest.mocked(getReportGuidance).mockResolvedValue(readyBody());

    await renderGuidance();

    expect(await screen.findByText('Fictional Helpline')).toBeTruthy();
    expect(screen.getByText('0110000000')).toBeTruthy();
    expect(screen.getByText('https://example.invalid/support')).toBeTruthy();
    expect(screen.getByText('24/7')).toBeTruthy();
    expect(screen.getByText('Fictional verified passage.')).toBeTruthy();
    expect(screen.getByText('Fixture Act, Section 1')).toBeTruthy();
    expect(screen.getByText('DEMO - not real law')).toBeTruthy();
    expect(screen.getByText(notice.en)).toBeTruthy();
    expect(getReportGuidance).toHaveBeenCalledWith(REPORT_ID, expect.any(AbortSignal));
  });

  it('shows a clear no-resources message and the notice when unavailable', async () => {
    jest.mocked(getReportGuidance).mockResolvedValue(unavailableBody());

    await renderGuidance();

    expect(await screen.findByText(/No support resources or legal passages were found/)).toBeTruthy();
    expect(screen.queryByText('Analysing...')).toBeNull();
    expect(screen.getByText(notice.en)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Done' })).toBeTruthy();
  });

  it('keeps analysing while pending, retries every three seconds, and offers retry after about thirty seconds', async () => {
    jest.useFakeTimers();
    jest.mocked(getReportGuidance).mockResolvedValue(pendingBody());

    await renderGuidance();
    await act(async () => { await jest.advanceTimersByTimeAsync(0); });

    expect(screen.getByText('Analysing...')).toBeTruthy();
    expect(getReportGuidance).toHaveBeenCalledTimes(1);

    await act(async () => { await jest.advanceTimersByTimeAsync(3000); });
    expect(getReportGuidance).toHaveBeenCalledTimes(2);

    await act(async () => { await jest.advanceTimersByTimeAsync(27000); });
    expect(screen.getByText('Try again')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    expect(getReportGuidance).toHaveBeenCalledTimes(11);
  });

  it('shows the ready empty state and keeps the notice visible', async () => {
    jest.mocked(getReportGuidance).mockResolvedValue(emptyReadyBody());

    await renderGuidance();

    expect(await screen.findByText(/No support resources or legal passages were found/)).toBeTruthy();
    expect(screen.getByText(notice.en)).toBeTruthy();
  });

  it('shows a distinct lookup failure, preserves partial guidance, and retries', async () => {
    jest.mocked(getReportGuidance).mockResolvedValue(lookupFailedBody());

    await renderGuidance();

    expect(await screen.findByText("Couldn't load resources or legal information. Try again.")).toBeTruthy();
    expect(screen.getByText('Fictional Helpline')).toBeTruthy();
    expect(screen.getByText(notice.en)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();

    fireEvent.press(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(getReportGuidance).toHaveBeenCalledTimes(2));
  });

  it('shows the error state when the authenticated API request fails', async () => {
    jest.mocked(getReportGuidance).mockRejectedValue(new Error('request failed'));

    await renderGuidance();

    expect(await screen.findByText('Try again')).toBeTruthy();
  });
});
