import { act, fireEvent, screen, waitFor } from '@testing-library/react-native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { Text } from 'react-native-paper';

import { RootNavigator } from '../app/navigation/RootNavigator';
import type { ReportStackParamList } from '../app/navigation/navigation.types';
import { useReportingDraft } from '../features/reporting/reportDraft';
import type { DraftConsentNoticeLocale, ReportingDraft } from '../features/reporting/reportDraftState';
import { ReportConsentScreen } from '../features/reporting/screens/ReportConsentScreen';
import i18n from '../i18n';
import type { ConsentNoticeLocale } from '../services/contracts/reporting';
import { testServices } from './fakes/services';
import { renderWithProviders } from './renderWithProviders';

type Props = NativeStackScreenProps<ReportStackParamList, 'ReportConsent'>;

function consentNotice(locale: DraftConsentNoticeLocale): ConsentNoticeLocale {
  return {
    published: true,
    text_needs_native_review: locale !== 'en',
    title: `Notice title ${locale}`,
    intro: `Notice intro ${locale}`,
    option_anonymous_label: `Anonymous ${locale}`,
    option_anonymous_text: `Anonymous explanation ${locale}`,
    option_share_label: `Share identity ${locale}`,
    option_share_text: `Identity explanation ${locale}`,
    footer: `Notice footer ${locale}`,
  };
}

let draftSnapshot: ReportingDraft | undefined;

function DraftProbe() {
  const { draft } = useReportingDraft();
  draftSnapshot = draft;
  return <Text testID="consent-draft">{`${draft.consentChoice}|${draft.consentNoticeVersion ?? ''}|${draft.consentNoticeLocale ?? ''}`}</Text>;
}

async function openConsentInFlow() {
  const rendered = await renderWithProviders(<><RootNavigator /><DraftProbe /></>);
  await fireEvent.press(screen.getByLabelText('Report incident tab'));
  await screen.findByText('What happened?');
  await fireEvent.changeText(screen.getByLabelText('What happened?'), 'I want to share what happened.');
  await fireEvent.press(screen.getByText('Next'));
  await fireEvent.press(await screen.findByText('This happened to me'));
  await fireEvent.press(screen.getByText('Next'));
  await screen.findByText('When and where?');
  await fireEvent.press(screen.getByText('Next'));
  await screen.findByText('Your identity is your choice');
  return rendered;
}

async function renderConsentScreen(locale: DraftConsentNoticeLocale) {
  await i18n.changeLanguage(locale);
  const navigation = { navigate: jest.fn(), goBack: jest.fn() } as unknown as Props['navigation'];
  const route = { key: 'ReportConsent', name: 'ReportConsent', params: undefined };
  const rendered = await renderWithProviders(
    <>
      <ReportConsentScreen navigation={navigation} route={route as Props['route']} />
      <DraftProbe />
    </>,
  );
  return { ...rendered, navigation };
}

describe('Consent report screen', () => {
  beforeEach(async () => {
    jest.clearAllMocks();
    draftSnapshot = undefined;
    await i18n.changeLanguage('en');
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it.each(['en', 'si', 'ta'] as const)('shows the v1 notice fields for the current interface language (%s)', async (locale) => {
    const getNotice = jest.spyOn(testServices.reports, 'getConsentNotice')
      .mockImplementation(async (_country, _version, requestedLocale) => ({
        mode: 'api',
        data: consentNotice(requestedLocale),
      }));
    const { queryClient, unmount } = await renderConsentScreen(locale);
    const notice = consentNotice(locale);

    expect(await screen.findByText(notice.title)).toBeTruthy();
    expect(screen.getByText(notice.intro)).toBeTruthy();
    expect(screen.getByRole('radio', { name: notice.option_anonymous_label }).props.accessibilityState.checked).toBe(true);
    expect(screen.getByText(notice.option_anonymous_text)).toBeTruthy();
    expect(screen.getByRole('radio', { name: notice.option_share_label }).props.accessibilityState.checked).toBe(false);
    expect(screen.getByText(notice.option_share_text)).toBeTruthy();
    expect(screen.getByText(notice.footer)).toBeTruthy();
    expect(getNotice).toHaveBeenCalledWith(
      'lk',
      'v1',
      locale,
      expect.objectContaining({ signal: expect.anything() }),
    );
    expect(draftSnapshot?.consentNoticeVersion).toBe('v1');
    expect(draftSnapshot?.consentNoticeLocale).toBe(locale);
    expect(screen.getByTestId('consent-draft').props.children).toBe(`anonymous|v1|${locale}`);

    unmount();
    queryClient.clear();
  });

  it('keeps the selected choice when navigating back and returning to Consent', async () => {
    jest.spyOn(testServices.reports, 'getConsentNotice')
      .mockResolvedValue({ mode: 'api', data: consentNotice('en') });
    const { queryClient } = await openConsentInFlow();

    await fireEvent.press(screen.getByRole('radio', { name: 'Share identity en' }));
    expect(screen.getByTestId('consent-draft').props.children).toBe('share_identity|v1|en');
    await fireEvent.press(screen.getByText('Back'));
    await screen.findByText('When and where?');
    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('Notice title en');
    expect(screen.getByRole('radio', { name: 'Share identity en' }).props.accessibilityState.checked).toBe(true);

    await fireEvent.press(screen.getByRole('button', { name: 'Next' }));
    expect(await screen.findByText('Review and submit')).toBeTruthy();
    queryClient.clear();
  });

  it('shows loading and prevents continuing until the notice is available', async () => {
    let resolveNotice!: (value: Awaited<ReturnType<typeof testServices.reports.getConsentNotice>>) => void;
    const getNotice = jest.spyOn(testServices.reports, 'getConsentNotice').mockReturnValue(
      new Promise((resolve) => { resolveNotice = resolve; }),
    );
    const { queryClient } = await renderConsentScreen('en');

    expect(screen.getByText('Loading the consent information…')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Next' }).props.accessibilityState.disabled).toBe(true);
    await waitFor(() => { expect(getNotice).toHaveBeenCalled(); });
    await act(async () => {
      resolveNotice({ mode: 'api', data: consentNotice('en') });
    });
    expect(await screen.findByText('Notice title en')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Next' }).props.accessibilityState.disabled).toBe(false);
    queryClient.clear();
  });

  it('blocks Next after a load failure, hides server text, and succeeds on retry', async () => {
    const getNotice = jest.spyOn(testServices.reports, 'getConsentNotice')
      .mockRejectedValueOnce(new Error('private server response'))
      .mockResolvedValueOnce({ mode: 'api', data: consentNotice('en') });
    const { queryClient } = await renderConsentScreen('en');

    expect(await screen.findByText("We couldn't load the consent information. It must be visible before you continue.")).toBeTruthy();
    expect(screen.queryByText('private server response')).toBeNull();
    expect(screen.getByRole('button', { name: 'Next' }).props.accessibilityState.disabled).toBe(true);

    await fireEvent.press(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Notice title en')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Next' }).props.accessibilityState.disabled).toBe(false);
    expect(getNotice).toHaveBeenCalledTimes(2);
    queryClient.clear();
  });

  it('labels mock consent notices as demo-only', async () => {
    const { queryClient } = await renderConsentScreen('en');
    expect(await screen.findByText('DEMO ONLY: this sample notice is not official. No report will be sent or saved.')).toBeTruthy();
    expect(screen.getAllByText('DEMO ONLY: this is not a real consent notice.').length).toBeGreaterThan(0);
    queryClient.clear();
  });
});
