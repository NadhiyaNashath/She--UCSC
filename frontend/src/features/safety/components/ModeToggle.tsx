import { StyleSheet, View } from 'react-native';
import { useTranslation } from 'react-i18next';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import type { TravelMode } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

const ICONS: Record<TravelMode, string> = { walk: 'walk', drive: 'car' };

// A small walk/drive switch. The chosen mode shows its name; the other is just
// its icon, still named for screen readers.
export function ModeToggle({ value, modes, onChange }: {
  value: TravelMode; modes: TravelMode[]; onChange: (mode: TravelMode) => void;
}) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.track}>
      {modes.map((mode) => {
        const selected = mode === value;
        const name = t(`planner.${mode}`);
        return (
          <TouchableRipple
            key={mode}
            onPress={() => onChange(mode)}
            accessibilityRole="button"
            accessibilityState={{ selected, checked: selected }}
            accessibilityLabel={name}
            hitSlop={6}
            style={[styles.option, selected && styles.selected]}
          >
            <View style={styles.content}>
              <Icon source={ICONS[mode]} size={20} color={palette.navy} />
              {selected ? <Text variant="labelLarge" style={styles.label}>{name}</Text> : null}
            </View>
          </TouchableRipple>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  track: {
    flexDirection: 'row', gap: 2, padding: 3, borderRadius: tokens.radii.pill, backgroundColor: palette.navySoft,
  },
  option: { minWidth: 40, height: 34, justifyContent: 'center', borderRadius: tokens.radii.pill },
  selected: { backgroundColor: palette.mint },
  content: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingHorizontal: 10 },
  label: { color: palette.navy, fontWeight: '700' },
});
