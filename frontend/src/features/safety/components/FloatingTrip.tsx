import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// The two places of the journey, floating over the screen once the planner has
// scrolled away, so the map is always read against them. Tapping goes back.
export function FloatingTrip({ origin, destination, onPress }: {
  origin: string | null; destination: string | null; onPress: () => void;
}) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.card} testID="floating-trip">
      <TouchableRipple onPress={onPress} accessibilityRole="button"
        accessibilityLabel={`${t('planner.editTrip')}. ${t('planner.start')}: ${origin ?? '-'}. ${t('planner.end')}: ${destination ?? '-'}`}>
        <View style={styles.row}>
          <View style={styles.places}>
            <View style={styles.place}>
              <View style={styles.startDot} />
              <Text variant="labelLarge" style={[styles.name, !origin && styles.empty]} numberOfLines={1}>
                {origin ?? t('planner.start')}
              </Text>
            </View>
            <View style={styles.place}>
              <View style={styles.endDot}><Icon source="map-marker" size={14} color={palette.navy} /></View>
              <Text variant="labelLarge" style={[styles.name, !destination && styles.empty]} numberOfLines={1}>
                {destination ?? t('planner.end')}
              </Text>
            </View>
          </View>
          <View style={styles.edit}><Icon source="pencil-outline" size={18} color={palette.navy} /></View>
        </View>
      </TouchableRipple>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: tokens.radii.lg, overflow: 'hidden', backgroundColor: palette.surface, ...tokens.shadows.lift,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm, padding: tokens.spacing.md },
  places: { flex: 1, gap: tokens.spacing.sm },
  place: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  startDot: { width: 20, height: 20, borderRadius: 10, backgroundColor: palette.mint },
  endDot: {
    width: 20, height: 20, borderRadius: 10, backgroundColor: palette.coral, alignItems: 'center', justifyContent: 'center',
  },
  name: { flex: 1, color: palette.navy },
  empty: { color: palette.muted },
  edit: {
    width: 36, height: 36, borderRadius: 18, backgroundColor: palette.mintLight,
    alignItems: 'center', justifyContent: 'center',
  },
});
