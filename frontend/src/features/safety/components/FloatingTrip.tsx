import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// The two places of the journey in a compact card: in the planner once routes
// are compared, and floating over the screen after it has scrolled away, so the
// map is always read against them. Tapping opens the inputs again.
export function FloatingTrip({ origin, destination, onPress, testID = 'floating-trip' }: {
  origin: string | null; destination: string | null; onPress: () => void; testID?: string;
}) {
  const { t } = useTranslation('safety');
  const places = [
    { key: 'start', name: origin, fallback: t('planner.start') },
    { key: 'end', name: destination, fallback: t('planner.end') },
  ] as const;
  return (
    <View style={styles.card} testID={testID}>
      <TouchableRipple onPress={onPress} accessibilityRole="button"
        accessibilityLabel={`${t('planner.editTrip')}. ${t('planner.start')}: ${origin ?? '-'}. ${t('planner.end')}: ${destination ?? '-'}`}>
        <View style={styles.row}>
          {/* The planner's rail in miniature: start, the road, destination. */}
          <View style={styles.rail}>
            <View style={[styles.stop, styles.stopStart]}><View style={styles.stopCore} /></View>
            <View style={styles.connector} />
            <View style={[styles.stop, styles.stopEnd]}>
              <Icon source="map-marker" size={13} color={palette.navy} />
            </View>
          </View>
          <View style={styles.places}>
            {places.map((place, index) => (
              <View key={place.key} style={[styles.place, index > 0 && styles.divided]}>
                <Text variant="labelLarge" style={[styles.name, !place.name && styles.empty]} numberOfLines={1}>
                  {place.name ?? place.fallback}
                </Text>
              </View>
            ))}
          </View>
          <View style={styles.edit}><Icon source="pencil-outline" size={18} color={palette.navy} /></View>
        </View>
      </TouchableRipple>
    </View>
  );
}

const ROW = 30;
const STOP = 20;

const styles = StyleSheet.create({
  card: {
    borderRadius: 20, overflow: 'hidden', backgroundColor: palette.surface,
    borderWidth: 1.5, borderColor: palette.mint, ...tokens.shadows.lift,
  },
  row: {
    flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm,
    paddingVertical: tokens.spacing.sm, paddingLeft: tokens.spacing.md, paddingRight: tokens.spacing.sm,
  },
  // Stops sit level with their rows: each is centred in a row's height.
  rail: { height: ROW * 2, alignItems: 'center', paddingVertical: (ROW - STOP) / 2 },
  stop: { width: STOP, height: STOP, borderRadius: STOP / 2, alignItems: 'center', justifyContent: 'center' },
  stopStart: { backgroundColor: palette.mint },
  stopEnd: { backgroundColor: palette.coral },
  stopCore: { width: 6, height: 6, borderRadius: 3, backgroundColor: palette.navy },
  connector: { width: 2, flex: 1, marginVertical: 2, borderRadius: 1, backgroundColor: palette.mint },
  places: { flex: 1 },
  place: { height: ROW, justifyContent: 'center' },
  divided: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: palette.border },
  name: { color: palette.navy },
  empty: { color: palette.muted, fontWeight: '400' },
  edit: {
    width: 36, height: 36, borderRadius: 18, backgroundColor: palette.mintLight,
    alignItems: 'center', justifyContent: 'center',
  },
});
