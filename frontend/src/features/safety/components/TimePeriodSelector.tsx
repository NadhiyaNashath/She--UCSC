import { useTranslation } from 'react-i18next';
import { ScrollView, StyleSheet, View } from 'react-native';
import { Chip } from 'react-native-paper';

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
      {/* No visible heading: the chips name themselves, and the one marked "(now)"
          is the current period. Screen readers still hear what they filter. */}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row}
        accessibilityLabel={t('timePeriod.label')}>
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
  row: { gap: tokens.spacing.xs, paddingRight: tokens.spacing.md },
  chip: { backgroundColor: palette.navySoft, borderRadius: tokens.radii.pill },
  now: { backgroundColor: palette.coralSoft },
  selected: { backgroundColor: palette.mint },
  selectedText: { color: palette.navy, fontWeight: '700' },
});
