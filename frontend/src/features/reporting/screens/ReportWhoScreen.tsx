import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { Pressable, StyleSheet, View } from 'react-native';
import { useTranslation } from 'react-i18next';
import { Icon, Text } from 'react-native-paper';

import type { ReportStackParamList } from '../../../app/navigation/navigation.types';
import { AppButton } from '../../../shared/components/AppButton';
import { StepLayout } from '../../../shared/layouts/StepLayout';
import { tokens } from '../../../shared/theme/tokens';
import type { DraftSubject } from '../reportDraftState';
import { useReportingDraft } from '../reportDraft';

type Props = NativeStackScreenProps<ReportStackParamList, 'ReportWho'>;

export function ReportWhoScreen({ navigation }: Props) {
  const { t } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const { draft, updateDraft } = useReportingDraft();
  const choices: Array<{ value: DraftSubject; label: string }> = [
    { value: 'me', label: t('who.me') },
    { value: 'someone_else', label: t('who.someoneElse') },
  ];

  return (
    <StepLayout
      step={{ current: 2, total: 5 }}
      title={t('who.title')}
      subtitle={t('who.subtitle')}
      footer={(
        <>
          <AppButton mode="outlined" style={styles.flex} onPress={() => { navigation.goBack(); }}>
            {tc('back')}
          </AppButton>
          <AppButton
            mode="contained"
            style={styles.flex}
            disabled={!draft.subject}
            onPress={() => { navigation.navigate('ReportWhen'); }}
          >
            {tc('next')}
          </AppButton>
        </>
      )}
    >
      <Text variant="titleMedium" style={styles.question} accessibilityRole="header">
        {t('who.question')}
      </Text>
      <View accessibilityRole="radiogroup" accessibilityLabel={t('who.question')} style={styles.choices}>
        {choices.map(({ value, label }) => {
          const selected = draft.subject === value;
          return (
            <Pressable
              key={value}
              accessibilityRole="radio"
              accessibilityLabel={label}
              accessibilityState={{ checked: selected }}
              onPress={() => { updateDraft({ subject: value }); }}
              style={({ pressed }) => [
                styles.choice,
                selected && styles.selectedChoice,
                pressed && styles.pressedChoice,
              ]}
            >
              <Icon
                source={selected ? 'radiobox-marked' : 'radiobox-blank'}
                size={26}
                color={tokens.colors.navy}
              />
              <Text variant="titleMedium" style={styles.choiceText}>{label}</Text>
            </Pressable>
          );
        })}
      </View>
    </StepLayout>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  question: { color: tokens.colors.textPrimary },
  choices: { gap: tokens.spacing.md },
  choice: {
    minHeight: 88,
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.spacing.md,
    padding: tokens.spacing.lg,
    borderRadius: tokens.radii.md,
    borderWidth: 1,
    borderColor: tokens.colors.border,
    backgroundColor: tokens.colors.surface,
  },
  selectedChoice: { borderWidth: 2, borderColor: tokens.colors.navy, backgroundColor: tokens.colors.mintLight },
  pressedChoice: { opacity: 0.75 },
  choiceText: { flex: 1, color: tokens.colors.textPrimary },
});
