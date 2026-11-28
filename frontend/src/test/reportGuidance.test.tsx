import { act, render, screen } from '@testing-library/react-native';
import { NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { I18nextProvider } from 'react-i18next';
import { PaperProvider } from 'react-native-paper';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { ReportStackParamList } from '../app/navigation/navigation.types';
import { ReportGuidanceScreen } from '../features/reporting/screens/ReportGuidanceScreen';
import i18n from '../i18n';
import { theme } from '../shared/theme/theme';

const REPORT_ID = '00000000-0000-4000-8000-000000000201';
const Stack = createNativeStackNavigator<ReportStackParamList>();

const notice = {
  si: 'මෙය සාමාන්‍ය තොරතුරු පමණක් වන අතර නීති උපදෙස් නොවේ.',
  ta: 'இது பொதுவான தகவல் மட்டுமே; சட்ட ஆலோசனை அல்ல.',
  en: 'General information only; not legal advice.',
};

function response(body: unknown, ok = true) {
  return {
    ok,
    json: async () => body,
  } as unknown as Response;
}

function readyBody() {
  return {
    status: 'ready',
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
  };
}

function unavailableBody() {
  return {
    status: 'unavailable',
    language: 'en',
    resources: [],
    legal_passages: [],
    notice,
    localized_notice: notice.en,
  };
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
    await i18n.changeLanguage('en');
  });

  afterEach(() => {
    jest.useRealTimers();
    jest.restoreAllMocks();
  });

  it('shows support resources, legal passages, the DEMO badge and the localized notice when ready', async () => {
    const fetchMock = jest.spyOn(global, 'fetch')
      .mockResolvedValue(response(readyBody()));

    await renderGuidance();

    expect(await screen.findByText('Fictional Helpline')).toBeTruthy();
    expect(screen.getByText('0110000000')).toBeTruthy();
    expect(screen.getByText('https://example.invalid/support')).toBeTruthy();
    expect(screen.getByText('24/7')).toBeTruthy();
    expect(screen.getByText('Fictional verified passage.')).toBeTruthy();
    expect(screen.getByText('Fixture Act, Section 1')).toBeTruthy();
    expect(screen.getByText('DEMO - not real law')).toBeTruthy();
    expect(screen.getByText(notice.en)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledWith(`/reports/${REPORT_ID}/guidance`);
  });

  it('shows the calm fallback and no loading state when the analysis is unavailable', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValue(response(unavailableBody()));

    await renderGuidance();

    expect(await screen.findByText(/No additional support or legal information/)).toBeTruthy();
    expect(screen.queryByText('Analysing...')).toBeNull();
    expect(screen.getByRole('button', { name: 'Done' })).toBeTruthy();
  });

  it('keeps analysing while pending, retries every three seconds, and offers retry after about thirty seconds', async () => {
    jest.useFakeTimers();
    const fetchMock = jest.spyOn(global, 'fetch')
      .mockResolvedValue(response({ ...unavailableBody(), status: 'pending' }));

    await renderGuidance();
    await act(async () => { await jest.advanceTimersByTimeAsync(0); });

    expect(screen.getByText('Analysing...')).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await act(async () => { await jest.advanceTimersByTimeAsync(3000); });
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await act(async () => { await jest.advanceTimersByTimeAsync(27000); });
    expect(screen.getByText('Try again')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  });

  it.each([
    ['an unknown status', { status: 'not_ready' }],
    ['a missing status', {}],
    ['a null body', null],
  ])('shows the error state for %s', async (_label, body) => {
    jest.spyOn(global, 'fetch').mockResolvedValue(response(body));

    await renderGuidance();

    expect(await screen.findByText('Try again')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  });

  it('shows the error state when the response cannot be parsed', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValue({
      ok: true,
      json: async () => { throw new Error('bad json'); },
    } as unknown as Response);

    await renderGuidance();

    expect(await screen.findByText('Try again')).toBeTruthy();
  });

  it('shows the error state when the request fails', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValue(response({}, false));

    await renderGuidance();

    expect(await screen.findByText('Try again')).toBeTruthy();
  });
});
