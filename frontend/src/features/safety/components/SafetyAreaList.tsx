import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Text, TouchableRipple } from 'react-native-paper';

import type { Hotspot } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

interface SafetyAreaListProps {
  hotspots: Hotspot[];
  windowDays: number;
  selectedId: string | null;
  onSelect: (hotspot: Hotspot) => void;
}

// The text alternative to the map: every area can be found and opened without
// seeing or touching the map. Shown when its toggle under the map is opened.
export function SafetyAreaList({ hotspots, windowDays, selectedId, onSelect }: SafetyAreaListProps) {
  const { t } = useTranslation('safety');
  if (hotspots.length === 0) return null;

  return (
    <View style={styles.list} testID="area-list">
      {hotspots.map((hotspot) => {
        const selected = hotspot.id === selectedId;
        const name = hotspot.areaName ?? t('map.areaTitle');
        const count = t('map.reportCount', { count: hotspot.reportCount, days: windowDays });
        return (
          <TouchableRipple
            key={hotspot.id}
            onPress={() => onSelect(hotspot)}
            accessibilityRole="button"
            accessibilityState={{ selected }}
            accessibilityLabel={`${name}. ${count}`}
            style={[styles.item, selected && styles.selected]}
          >
            <View style={styles.row}>
              {/* The same coral circle and count as the area on the map. */}
              <View style={styles.countCircle}>
                <Text variant="titleMedium" style={styles.countNumber}>{hotspot.reportCount}</Text>
              </View>
              <View style={styles.text}>
                <Text variant="labelLarge" style={styles.name}>{name}</Text>
                <Text variant="bodyMedium">{count}</Text>
                <Text variant="bodySmall" style={styles.muted}>{t(`evidence.${hotspot.evidenceLevel}`)}</Text>
              </View>
            </View>
          </TouchableRipple>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  list: { gap: tokens.spacing.sm },
  item: { backgroundColor: tokens.colors.surface, borderRadius: tokens.radii.md, padding: tokens.spacing.md },
  selected: { backgroundColor: palette.mintLight },
  row: { flexDirection: 'row', gap: tokens.spacing.md, alignItems: 'center' },
  countCircle: {
    width: 44, height: 44, borderRadius: 22, backgroundColor: palette.coral, alignItems: 'center', justifyContent: 'center',
  },
  countNumber: { color: palette.navy, fontWeight: '800' },
  text: { flex: 1, gap: 2 },
  name: { color: tokens.colors.primaryDark },
  muted: { color: tokens.colors.textSecondary },
});
