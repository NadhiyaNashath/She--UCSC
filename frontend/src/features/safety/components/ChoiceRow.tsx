import { StyleSheet, View } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

export interface Choice<T extends string> {
  value: T;
  label: string;
  icon?: string;
  accessibilityLabel?: string;
}

// A flat one-of-many control: the chosen option is mint, the others a quiet
// wash. No outlines or shading, so it reads the same on every platform.
export function ChoiceRow<T extends string>({ value, choices, onChange }: {
  value: T; choices: Choice<T>[]; onChange: (value: T) => void;
}) {
  return (
    <View style={styles.row}>
      {choices.map((choice) => {
        const selected = choice.value === value;
        return (
          <TouchableRipple
            key={choice.value}
            onPress={() => onChange(choice.value)}
            accessibilityRole="button"
            accessibilityState={{ selected, checked: selected }}
            accessibilityLabel={choice.accessibilityLabel ?? choice.label}
            style={[styles.choice, selected && styles.selected]}
          >
            <View style={styles.content}>
              {choice.icon ? <Icon source={choice.icon} size={18} color={palette.navy} /> : null}
              <Text variant="labelLarge" style={[styles.label, selected && styles.labelSelected]}>
                {choice.label}
              </Text>
            </View>
          </TouchableRipple>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: tokens.spacing.sm },
  choice: {
    flex: 1, minHeight: 44, justifyContent: 'center', borderRadius: tokens.radii.pill,
    backgroundColor: palette.navySoft,
  },
  selected: { backgroundColor: palette.mint },
  content: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6,
    paddingHorizontal: tokens.spacing.sm, paddingVertical: tokens.spacing.xs,
  },
  label: { color: palette.navy, textAlign: 'center', flexShrink: 1 },
  labelSelected: { fontWeight: '700' },
});
