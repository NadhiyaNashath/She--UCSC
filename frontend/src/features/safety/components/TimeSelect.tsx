import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import type { TimePeriodFilter } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { BottomSheet } from './BottomSheet';
import { SheetChoice } from './OptionTile';
import { SlidingText } from './SlidingText';

// The report screen's six periods, plus "any".
const periods: TimePeriodFilter[] = [
  'all', 'morning', 'afternoon', 'evening', 'night', 'late_night', 'unknown',
];

// The time of day the map and routes are for: a small dropdown beside the extra
// time buttons.
export function TimeSelect({ value, current, onChange }: {
  value: TimePeriodFilter;
  // The period the device clock is in, marked so the default is not mistaken
  // for an arbitrary choice.
  current: TimePeriodFilter;
  onChange: (value: TimePeriodFilter) => void;
}) {
  const { t } = useTranslation('safety');
  const [choosing, setChoosing] = useState(false);
  const name = (period: TimePeriodFilter) => (period === current
    ? t('timePeriod.nowLabel', { period: t(`timePeriod.${period}`) })
    : t(`timePeriod.${period}`));

  return (
    <View style={styles.container}>
      <Text variant="labelMedium" style={styles.caption} numberOfLines={1}>{t('timePeriod.label')}</Text>
      <TouchableRipple testID="time-select" accessibilityRole="button" borderless hitSlop={6}
        accessibilityLabel={`${t('timePeriod.label')}: ${name(value)}`}
        onPress={() => setChoosing(true)} style={styles.dropdown}>
        <View style={styles.row}>
          <View style={styles.text}><SlidingText style={styles.name}>{name(value)}</SlidingText></View>
          <Icon source="chevron-down" size={16} color={palette.navy} />
        </View>
      </TouchableRipple>

      <BottomSheet visible={choosing} title={t('timePeriod.label')} closeLabel={t('map.closeAbout')}
        onClose={() => setChoosing(false)}>
        {periods.map((period) => (
          <SheetChoice key={period} testID={`time-option-${period}`} label={name(period)}
            selected={period === value}
            onPress={() => { setChoosing(false); onChange(period); }} />
        ))}
      </BottomSheet>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 2, gap: tokens.spacing.xs },
  caption: { color: palette.muted },
  // The same height and shape as the buttons beside it, outlined as a dropdown.
  dropdown: {
    minHeight: 36, justifyContent: 'center', borderRadius: tokens.radii.pill, backgroundColor: palette.surface,
    borderWidth: 1.5, borderColor: palette.mint,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: 2, paddingHorizontal: tokens.spacing.sm },
  // The room beside the arrow, which stays put while the words slide.
  text: { flex: 1 },
  name: { color: palette.navy, fontWeight: '700' },
});
