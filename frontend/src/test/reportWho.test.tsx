import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { createNavigationContainerRef, NavigationContainer } from '@react-navigation/native';
import { I18nextProvider } from 'react-i18next';
import { PaperProvider, Text } from 'react-native-paper';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { ReportStackParamList } from '../app/navigation/navigation.types';
import { useAuth } from '../features/account/authContext';
import { ReportNavigator } from '../features/reporting/ReportNavigator';
import { ReportDraftProvider, useReportingDraft } from '../features/reporting/reportDraft';
import i18n from '../i18n';
import { theme } from '../shared/theme/theme';

jest.mock('../features/account/authContext', () => ({ useAuth: jest.fn() }));
jest.mock('../features/reporting/screens/ReportWhenScreen', () => ({ ReportWhenScreen: () => null }));
jest.mock('expo-crypto', () => {
  let counter = 0;
  return {
    randomUUID: jest.fn(() => {
      counter += 1;
      return `00000000-0000-4000-8000-${counter.toString(16).padStart(12, '0')}`;
    }),
  };
});

function DraftProbe() {
  const { draft } = useReportingDraft();
  return <Text testID="subject-value">{draft.subject ?? 'unset'}</Text>;
}

async function renderReportFlow() {
  const navigationRef = createNavigationContainerRef<ReportStackParamList>();
  const view = await render(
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
    </I18nextProvider>,
  );
  return { navigationRef, view };
}

describe('Who report screen', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en');
    jest.mocked(useAuth).mockReturnValue({
      user: { id: 'reporter', name: 'Reporter', email: '' },
    } as ReturnType<typeof useAuth>);
  });

  it('starts unset, stores an explicit choice, and only then enables Next', async () => {
    const { navigationRef, view } = await renderReportFlow();
    await fireEvent.changeText(view.getByLabelText('What happened?'), 'I want to share what happened.');
    await fireEvent.press(view.getByText('Next'));
    await waitFor(() => { expect(navigationRef.getCurrentRoute()?.name).toBe('ReportWho'); });

    expect(view.getByTestId('subject-value').props.children).toBe('unset');
    expect(view.getByRole('radio', { name: 'This happened to me' }).props.accessibilityState.checked).toBe(false);
    expect(view.getByRole('radio', { name: 'I saw it happen to someone else' }).props.accessibilityState.checked).toBe(false);
    expect(view.getByRole('button', { name: 'Next' }).props.accessibilityState.disabled).toBe(true);

    await fireEvent.press(view.getByRole('radio', { name: 'I saw it happen to someone else' }));
    expect(view.getByTestId('subject-value').props.children).toBe('someone_else');
    expect(navigationRef.getCurrentRoute()?.name).toBe('ReportWho');
    expect(view.getByRole('button', { name: 'Next' }).props.accessibilityState.disabled).toBe(false);

    await fireEvent.press(view.getByRole('button', { name: 'Next' }));
    await waitFor(() => { expect(navigationRef.getCurrentRoute()?.name).toBe('ReportWhen'); });
  });

  it('returns to Describe with its text intact when Back is selected', async () => {
    const { navigationRef, view } = await renderReportFlow();
    const text = 'I want to share only what feels comfortable.';
    await fireEvent.changeText(view.getByLabelText('What happened?'), text);
    await fireEvent.press(view.getByText('Next'));
    await waitFor(() => { expect(navigationRef.getCurrentRoute()?.name).toBe('ReportWho'); });

    await fireEvent.press(view.getByText('Back'));
    await waitFor(() => { expect(navigationRef.getCurrentRoute()?.name).toBe('ReportDescribe'); });
    expect(view.getByLabelText('What happened?').props.value).toBe(text);
  });
});
