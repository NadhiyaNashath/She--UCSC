import { useTranslation } from 'react-i18next';
import { ScrollView, StyleSheet, View } from 'react-native';
import { Chip, Text } from 'react-native-paper';

import type { TimePeriodFilter } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

interface TimePeriodSelectorProps {
  value: TimePeriodFilter;
  // The period the device clock is in, marked so the default is not mistaken
  // for an arbitrary choice.
  currentPeriod: TimePeriodFilter;
  onChange: (value: TimePeriodFilter) => void;
}

// Her reported_time vocabulary has six values plus "any", too many for
// segmented buttons, so these scroll horizontally like a filter row.
const periods: TimePeriodFilter[] = [
  'all', 'morning', 'afternoon', 'evening', 'night', 'late_night', 'unknown',
];

export function TimePeriodSelector({ value, currentPeriod, onChange }: TimePeriodSelectorProps) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.container}>
      <View>
        <Text variant="labelLarge" style={styles.label}>{t('timePeriod.label')}</Text>
        <Text variant="bodySmall" style={styles.hint}>
          {t('timePeriod.defaultedToNow', { period: t(`timePeriod.${currentPeriod}`) })}
        </Text>
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row}>
        {periods.map((period) => (
          <Chip
            key={period}
            selected={value === period}
            showSelectedCheck={false}
            onPress={() => onChange(period)}
            accessibilityState={{ selected: value === period }}
            icon={period === currentPeriod ? 'clock-outline' : undefined}
            selectedColor={palette.navy}
            style={[styles.chip, period === currentPeriod && styles.now, value === period && styles.selected]}
            textStyle={value === period ? styles.selectedText : undefined}
          >
            {period === currentPeriod
              ? t('timePeriod.nowLabel', { period: t(`timePeriod.${period}`) })
              : t(`timePeriod.${period}`)}
          </Chip>
        ))}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { gap: tokens.spacing.sm },
  label: { color: palette.navy, fontWeight: '700' },
  hint: { color: palette.muted },
  row: { gap: tokens.spacing.xs, paddingRight: tokens.spacing.md },
  chip: { backgroundColor: palette.navySoft, borderRadius: tokens.radii.pill },
  now: { backgroundColor: palette.coralSoft },
  selected: { backgroundColor: palette.mint },
  selectedText: { color: palette.navy, fontWeight: '700' },
});
