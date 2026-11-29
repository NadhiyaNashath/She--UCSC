import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Text, TouchableRipple } from 'react-native-paper';

import type { ExtraTime, TravelMode } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { SlidingText } from './SlidingText';

const choices: ExtraTime[] = ['default', 'more', 'any'];

// The most extra time the traveller will give for a route nearer fewer reports,
// asked with the journey: three small buttons under the places, each showing
// its minutes. These are the server's limits per mode (EXTRA_TIME_LIMITS);
// where a trip falls inside them depends on its length.
export function ExtraTimeSelect({ value, mode, onChange }: {
  value: ExtraTime; mode: TravelMode; onChange: (value: ExtraTime) => void;
}) {
  const { t } = useTranslation('safety');
  const amount = (choice: ExtraTime) =>
    t(choice === 'any' ? 'extraTime.noLimit' : `extraTime.detail.${mode}.${choice}`);

  return (
    <View style={styles.container} testID="extra-time-select">
      <Text variant="labelMedium" style={styles.caption} numberOfLines={1}>{t('extraTime.label')}</Text>
      <View style={styles.row}>
        {choices.map((choice) => {
          const selected = choice === value;
          return (
            <TouchableRipple
              key={choice}
              testID={`extra-time-option-${choice}`}
              accessibilityRole="button"
              accessibilityState={{ selected }}
              accessibilityLabel={`${t('extraTime.label')}: ${amount(choice)}`}
              onPress={() => onChange(choice)}
              hitSlop={6}
              borderless
              style={[styles.choice, selected && styles.selected]}
            >
              <SlidingText style={styles.name}>{amount(choice)}</SlidingText>
            </TouchableRipple>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  // Wider than the time dropdown it shares the row with: three buttons.
  container: { flex: 5, gap: tokens.spacing.xs },
  caption: { color: palette.muted },
  row: { flexDirection: 'row', gap: tokens.spacing.xs },
  choice: {
    flex: 1, minHeight: 36, alignItems: 'center', justifyContent: 'center', paddingHorizontal: tokens.spacing.xs,
    borderRadius: tokens.radii.pill, backgroundColor: palette.navySoft,
  },
  selected: { backgroundColor: palette.mint },
  name: { color: palette.navy, fontWeight: '700' },
});
