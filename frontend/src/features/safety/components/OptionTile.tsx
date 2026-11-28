import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// A journey choice as a small raised tile: what it is, what is chosen, and a tap
// to change it.
export function OptionTile({
  icon, caption, value, trailing, accessibilityLabel, onPress, disabled = false, testID, style,
}: {
  icon: string; caption: string; value: string; trailing?: string; accessibilityLabel: string;
  onPress: () => void; disabled?: boolean; testID: string; style?: StyleProp<ViewStyle>;
}) {
  return (
    <View style={[styles.tile, disabled && styles.disabled, style]}>
      <TouchableRipple onPress={onPress} disabled={disabled} accessibilityRole="button"
        accessibilityState={{ disabled }} accessibilityLabel={accessibilityLabel} testID={testID}>
        <View style={styles.tileRow}>
          <View style={styles.tileIcon}><Icon source={icon} size={18} color={palette.navy} /></View>
          <View style={styles.flex}>
            <Text variant="labelSmall" style={styles.caption} numberOfLines={2}>{caption}</Text>
            <Text variant="labelLarge" style={styles.value} numberOfLines={2}>{value}</Text>
          </View>
          {trailing ? <Icon source={trailing} size={18} color={palette.navy} /> : null}
        </View>
      </TouchableRipple>
    </View>
  );
}

// One row of the sheet a tile opens.
export function SheetChoice({ label, detail, selected, onPress, testID }: {
  label: string; detail?: string; selected: boolean; onPress: () => void; testID: string;
}) {
  return (
    <TouchableRipple testID={testID} accessibilityRole="button" accessibilityState={{ selected }}
      style={[styles.choice, selected && styles.choiceSelected]} borderless onPress={onPress}>
      <View style={styles.choiceRow}>
        <View style={styles.flex}>
          <Text variant="bodyLarge" style={styles.value}>{label}</Text>
          {detail ? <Text variant="bodySmall" style={styles.caption}>{detail}</Text> : null}
        </View>
        {selected ? <Icon source="check" size={20} color={palette.navy} /> : null}
      </View>
    </TouchableRipple>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  tile: { borderRadius: 16, overflow: 'hidden', backgroundColor: palette.surface, ...tokens.shadows.card },
  disabled: { opacity: 0.6 },
  tileRow: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 10, paddingVertical: 8 },
  tileIcon: {
    width: 30, height: 30, borderRadius: 15, alignItems: 'center', justifyContent: 'center',
    backgroundColor: palette.mintLight,
  },
  caption: { color: palette.muted },
  value: { color: palette.navy, fontWeight: '700' },
  choice: { borderRadius: tokens.radii.md },
  choiceSelected: { backgroundColor: palette.mintLight },
  choiceRow: {
    flexDirection: 'row', alignItems: 'center', minHeight: 48, gap: tokens.spacing.sm,
    paddingHorizontal: tokens.spacing.md, paddingVertical: tokens.spacing.xs,
  },
});
