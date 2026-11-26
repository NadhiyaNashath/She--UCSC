import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Text, TouchableRipple } from 'react-native-paper';

import type { Hotspot } from '../../../services/contracts';
import { SectionCard } from '../../../shared/components/SectionCard';
import { tokens } from '../../../shared/theme/tokens';
import { hotspotFill } from '../constants/issueTypes';

interface SafetyAreaListProps {
  hotspots: Hotspot[];
  windowDays: number;
  selectedId: string | null;
  onSelect: (hotspot: Hotspot) => void;
}

// The text alternative to the map: every area can be found and opened without
// seeing or touching the map. Folded by default so the journey leads.
export function SafetyAreaList({ hotspots, windowDays, selectedId, onSelect }: SafetyAreaListProps) {
  const { t } = useTranslation('safety');
  if (hotspots.length === 0) return null;

  return (
    <SectionCard title={t('map.listTitle')} icon="format-list-bulleted" defaultOpen={false}
      badge={<Text variant="labelLarge">{hotspots.length}</Text>} testID="area-list">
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
              <View style={[styles.swatch, { backgroundColor: hotspotFill(hotspot.intensity) }]} />
              <View style={styles.text}>
                <Text variant="labelLarge" style={styles.name}>{name}</Text>
                <Text variant="bodyMedium">{count}</Text>
                <Text variant="bodySmall" style={styles.muted}>{t(`evidence.${hotspot.evidenceLevel}`)}</Text>
              </View>
            </View>
          </TouchableRipple>
        );
      })}
    </SectionCard>
  );
}

const styles = StyleSheet.create({
  item: { borderWidth: 1, borderColor: tokens.colors.border, borderRadius: tokens.radii.sm, padding: tokens.spacing.md },
  selected: { borderColor: tokens.colors.primaryDark, borderWidth: 2 },
  row: { flexDirection: 'row', gap: tokens.spacing.md, alignItems: 'stretch' },
  swatch: { width: 8, borderRadius: 4 },
  text: { flex: 1, gap: 2 },
  name: { color: tokens.colors.primaryDark },
  muted: { color: tokens.colors.textSecondary },
});
