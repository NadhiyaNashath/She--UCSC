import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';

import type { ReportStackParamList } from '../../app/navigation/navigation.types';
import { tokens } from '../../shared/theme/tokens';
import { SosPill } from '../emergency';
import { ReportDescribeScreen } from './screens/ReportDescribeScreen';
import { ReportConsentScreen } from './screens/ReportConsentScreen';
import { ReportReviewScreen } from './screens/ReportReviewScreen';
import { ReportGuidanceScreen } from './screens/ReportGuidanceScreen';
import { ReportLocationPickerScreen } from './screens/ReportLocationPickerScreen';
import { ReportSubmittedScreen } from './screens/ReportSubmittedScreen';
import { ReportWhenScreen } from './screens/ReportWhenScreen';
import { ReportWhoScreen } from './screens/ReportWhoScreen';

const Stack = createNativeStackNavigator<ReportStackParamList>();
const renderSos = () => <SosPill />;

// The draft lives above the stack so it survives navigation and is cleared on Done or Start over.
export function ReportNavigator() {
  const { t } = useTranslation('reporting');
  return (
      <Stack.Navigator
        screenOptions={{
          title: t('headerTitle'),
          headerRight: renderSos,
          headerBackButtonDisplayMode: 'minimal',
          headerTintColor: tokens.colors.navy,
          headerTitleStyle: { color: tokens.colors.textPrimary },
          headerStyle: { backgroundColor: tokens.colors.surface },
          headerShadowVisible: false,
          contentStyle: { backgroundColor: tokens.colors.screenBackground },
        }}
      >
        <Stack.Screen name="ReportDescribe" component={ReportDescribeScreen} />
        <Stack.Screen name="ReportWho" component={ReportWhoScreen} />
        <Stack.Screen name="ReportWhen" component={ReportWhenScreen} />
        <Stack.Screen name="ReportConsent" component={ReportConsentScreen} />
        <Stack.Screen name="ReportReview" component={ReportReviewScreen} />
        <Stack.Screen
          name="ReportSubmitted"
          component={ReportSubmittedScreen}
          options={{ headerBackVisible: false, gestureEnabled: false }}
        />
        <Stack.Screen name="ReportGuidance" component={ReportGuidanceScreen} />
        <Stack.Screen name="ReportLocationPicker" component={ReportLocationPickerScreen} />
      </Stack.Navigator>
  );
}
