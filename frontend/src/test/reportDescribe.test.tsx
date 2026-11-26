import { fireEvent, render } from '@testing-library/react-native';
import { type NativeStackScreenProps } from '@react-navigation/native-stack';
import { I18nextProvider } from 'react-i18next';
import { PaperProvider, Text } from 'react-native-paper';

import type { ReportStackParamList } from '../app/navigation/navigation.types';
import { useAuth } from '../features/account/authContext';
import { ReportDraftProvider, useReportingDraft } from '../features/reporting/reportDraft';
import { ReportDescribeScreen } from '../features/reporting/screens/ReportDescribeScreen';
import i18n from '../i18n';
import { theme } from '../shared/theme/theme';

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

type DescribeProps = NativeStackScreenProps<ReportStackParamList, 'ReportDescribe'>;

function DraftProbe() {
  const { draft } = useReportingDraft();
  return <Text testID="draft-text">{draft.confirmedText}</Text>;
}

async function renderDescribe() {
  const rootNavigate = jest.fn();
  const navigation = {
    navigate: jest.fn(),
    getParent: () => ({ getParent: () => ({ navigate: rootNavigate }) }),
  } as unknown as DescribeProps['navigation'];
  const route = {
    key: 'report-describe-test',
    name: 'ReportDescribe',
    params: undefined,
  } as DescribeProps['route'];

  const view = await render(
    <I18nextProvider i18n={i18n}>
      <PaperProvider theme={theme}>
        <ReportDraftProvider>
          <ReportDescribeScreen navigation={navigation} route={route} />
          <DraftProbe />
        </ReportDraftProvider>
      </PaperProvider>
    </I18nextProvider>,
  );
  return { navigation, rootNavigate, view };
}

describe('Describe report screen', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en');
    jest.mocked(useAuth).mockReturnValue({
      user: { id: 'reporter', name: 'Reporter', email: '' },
    } as ReturnType<typeof useAuth>);
  });

  it('blocks empty text and moves to Who only when there is non-space text', async () => {
    const { navigation, view } = await renderDescribe();
    const input = view.getByLabelText('What happened?');
    await fireEvent.changeText(input, ' \t\n ');
    await fireEvent.press(view.getByText('Next'));
    expect(view.getByText('Write at least one non-space character to continue.')).toBeTruthy();
    expect(navigation.navigate).not.toHaveBeenCalled();

    await fireEvent.changeText(input, 'This is what happened.');
    expect(view.getByTestId('draft-text').props.children).toBe('This is what happened.');
    await fireEvent.press(view.getByText('Next'));
    expect(navigation.navigate).toHaveBeenCalledWith('ReportWho');
  });

  it.each([
    ['Sinhala', 'අ'],
    ['Tamil', 'அ'],
  ])('counts and limits %s text by Unicode code point', async (_language, character) => {
    const { view } = await renderDescribe();
    const input = view.getByLabelText('What happened?');
    const accepted = `${character.repeat(1999)}🌸`;
    await fireEvent.changeText(input, accepted);
    expect(view.getByText('2000 / 2000')).toBeTruthy();
    expect(view.getByTestId('draft-text').props.children).toBe(accepted);

    await fireEvent.changeText(input, `${accepted}${character}`);
    expect(view.getByTestId('draft-text').props.children).toBe(accepted);
    expect(Array.from(view.getByTestId('draft-text').props.children as string)).toHaveLength(2000);
  });

  it('opens SOS without clearing the in-memory draft', async () => {
    const { rootNavigate, view } = await renderDescribe();
    const text = 'I want help but will share only this much.';
    await fireEvent.changeText(view.getByLabelText('What happened?'), text);
    await fireEvent.press(view.getByText('Open SOS options'));

    expect(rootNavigate).toHaveBeenCalledWith('Sos');
    expect(view.getByTestId('draft-text').props.children).toBe(text);
  });
});
