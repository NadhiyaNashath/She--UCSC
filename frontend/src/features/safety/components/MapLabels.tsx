import { StyleSheet, Text, View } from 'react-native';
import { Icon } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';

// Small labels drawn on the map itself, so a route's time and an area's report
// count can be read without opening a card.

export function RouteDurationLabel({ minutes, extraMinutes, selected }: {
  minutes: number;
  extraMinutes: number;
  selected: boolean;
}) {
  return (
    <View style={[styles.routeLabel, selected ? styles.routeLabelSelected : null]}>
      <Text style={[styles.routeText, selected ? styles.routeTextSelected : null]}>
        {`${minutes} min`}
      </Text>
      {extraMinutes > 0 ? (
        <Text style={[styles.routeExtra, selected ? styles.routeTextSelected : null]}>
          {`+${extraMinutes}`}
        </Text>
      ) : null}
    </View>
  );
}

export function HotspotCountLabel({ count, color, selected = false }: {
  count: number;
  color: string;
  selected?: boolean;
}) {
  return (
    <View style={[styles.hotspotLabel, { borderColor: color }, selected ? styles.hotspotSelected : null]}>
      <Text style={[styles.hotspotText, { color }, selected ? styles.hotspotTextSelected : null]}>
        {String(count)}
      </Text>
    </View>
  );
}

// A police station near the chosen route: a small badge, distinct from area counts.
export function HelpPointPin() {
  return (
    <View style={styles.helpPin}>
      <Icon source="police-badge" size={14} color={tokens.colors.surface} />
    </View>
  );
}

// The traveller's position: navy with a white ring, legible on any tile.
export function LivePositionDot() {
  return <View style={styles.liveDot} />;
}

const styles = StyleSheet.create({
  helpPin: {
    width: 24,
    height: 24,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: tokens.colors.primaryDark,
    borderWidth: 2,
    borderColor: tokens.colors.surface,
  },
  liveDot: {
    width: 20,
    height: 20,
    borderRadius: 10,
    backgroundColor: tokens.colors.primaryDark,
    borderWidth: 4,
    borderColor: tokens.colors.surface,
  },
  routeLabel: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: tokens.radii.sm,
    backgroundColor: tokens.colors.surface,
    borderWidth: 1,
    borderColor: tokens.colors.border,
  },
  routeLabelSelected: {
    backgroundColor: tokens.colors.primaryDark,
    borderColor: tokens.colors.primaryDark,
  },
  routeText: { fontSize: 13, fontWeight: '600', color: tokens.colors.textPrimary },
  routeTextSelected: { color: tokens.colors.textOnDark },
  routeExtra: { fontSize: 12, color: tokens.colors.textSecondary },
  hotspotLabel: {
    minWidth: 26,
    height: 26,
    borderRadius: 13,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 4,
    backgroundColor: tokens.colors.surface,
    borderWidth: 2,
  },
  hotspotText: { fontSize: 13, fontWeight: '700' },
  // Filled, larger and ringed in white: the area whose card is open.
  hotspotSelected: {
    minWidth: 36, height: 36, borderRadius: 18, borderWidth: 3,
    borderColor: tokens.colors.surface, backgroundColor: tokens.colors.primaryDark,
  },
  hotspotTextSelected: { fontSize: 15, color: tokens.colors.textOnDark },
});
