import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { HelperText, Text, TextInput } from 'react-native-paper';

import type { ReportStackParamList } from '../../../app/navigation/navigation.types';
import { AppButton } from '../../../shared/components/AppButton';
import { InfoNote } from '../../../shared/components/InfoNote';
import { StepLayout } from '../../../shared/layouts/StepLayout';
import { tokens } from '../../../shared/theme/tokens';
import { REPORT_TEXT_MAX_CODE_POINTS } from '../../../services/contracts/reporting';
import { useReportingDraft } from '../reportDraft';

type Props = NativeStackScreenProps<ReportStackParamList, 'ReportDescribe'>;
const COUNTER_THRESHOLD = REPORT_TEXT_MAX_CODE_POINTS - 50;

function limitCodePoints(value: string): string {
  const characters = Array.from(value);
  return characters.length > REPORT_TEXT_MAX_CODE_POINTS
    ? characters.slice(0, REPORT_TEXT_MAX_CODE_POINTS).join('')
    : value;
}

export function ReportDescribeScreen({ navigation }: Props) {
  const { t } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const { draft, updateDraft } = useReportingDraft();
  const [attempted, setAttempted] = useState(false);

  const characterCount = Array.from(draft.confirmedText).length;
  const hasText = draft.confirmedText.trim().length > 0;
  const showEmptyError = attempted && !hasText;

  const onNext = () => {
    setAttempted(true);
    if (!hasText) return;
    updateDraft({ inputMethod: 'text' });
    navigation.navigate('ReportWho');
  };

  return (
    <StepLayout
      step={{ current: 1, total: 5 }}
      title={t('describe.title')}
      subtitle={t('describe.subtitle')}
      footer={<AppButton mode="contained" style={styles.flex} onPress={onNext}>{tc('next')}</AppButton>}
    >
      <View style={styles.emergency}>
        <Text variant="titleMedium" style={styles.emergencyPrompt}>{t('describe.inDanger')}</Text>
        <AppButton
          mode="contained"
          buttonColor={tokens.colors.sos}
          onPress={() => { navigation.getParent()?.getParent()?.navigate('Sos'); }}
        >
          {t('describe.openSos')}
        </AppButton>
      </View>

      <View style={styles.field}>
        <TextInput
          mode="outlined"
          multiline
          value={draft.confirmedText}
          onChangeText={(text) => { updateDraft({ confirmedText: limitCodePoints(text), inputMethod: 'text' }); }}
          placeholder={t('describe.placeholder')}
          accessibilityLabel={t('describe.a11yLabel')}
          error={showEmptyError}
          outlineColor={tokens.colors.textSecondary}
          activeOutlineColor={tokens.colors.navy}
          style={styles.input}
          textAlignVertical="top"
        />
        {characterCount >= COUNTER_THRESHOLD ? (
          <Text variant="labelMedium" style={styles.counter}>
            {t('describe.counter', { count: characterCount, max: REPORT_TEXT_MAX_CODE_POINTS })}
          </Text>
        ) : null}
        <HelperText type="error" visible={showEmptyError} style={styles.error}>
          {t('describe.emptyError')}
        </HelperText>
      </View>

      <InfoNote text={t('describe.reviewNote')} />
      <Text variant="bodyMedium" style={styles.leaveNote}>{t('describe.leaveNote')}</Text>
    </StepLayout>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  emergency: { gap: tokens.spacing.xs },
  emergencyPrompt: { color: tokens.colors.textPrimary },
  field: { gap: tokens.spacing.xs },
  input: { minHeight: 180, backgroundColor: tokens.colors.surface, fontSize: tokens.typography.body.fontSize },
  counter: { alignSelf: 'flex-end', color: tokens.colors.textSecondary },
  error: { paddingHorizontal: 0 },
  leaveNote: { color: tokens.colors.textSecondary },
});
