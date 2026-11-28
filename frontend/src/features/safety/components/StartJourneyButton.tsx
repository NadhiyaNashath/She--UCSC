import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { ActivityIndicator, Icon, Text, TouchableRipple } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import type { LiveJourney } from '../hooks/useLiveJourney';

// A small button in the map's corner that starts the chosen route. Anything
// that stopped a start is said above it.
export function StartJourneyButton({ journey, canStart }: { journey: LiveJourney; canStart: boolean }) {
  const { t } = useTranslation('safety');
  const starting = journey.status === 'starting';
  const problem = journey.status === 'denied' ? 'journey.locationDenied'
    : journey.status === 'unavailable' ? 'journey.locationUnavailable'
      : journey.status === 'failed' ? 'journey.startFailed' : null;
  const disabled = !canStart || starting;

  return (
    <View style={styles.dock} pointerEvents="box-none" testID="journey-start">
      {problem ? (
        <View style={styles.problem} accessibilityRole="alert">
          <Icon source="alert-circle-outline" size={18} color={tokens.colors.status.error} />
          <Text variant="bodySmall" style={styles.problemText}>{t(problem)}</Text>
        </View>
      ) : null}
      <View style={[styles.pill, disabled && styles.disabled]}>
        <TouchableRipple
          onPress={() => { void journey.start(); }}
          disabled={disabled}
          accessibilityRole="button"
          accessibilityState={{ disabled, busy: starting }}
          accessibilityLabel={t('journey.start')}
          rippleColor="rgba(255,255,255,0.2)"
          hitSlop={8}
        >
          <View style={styles.row}>
            <View style={styles.go}>
              {starting
                ? <ActivityIndicator size={16} color={palette.navy} />
                : <Icon source="navigation-variant" size={18} color={palette.navy} />}
            </View>
            <Text variant="labelLarge" style={styles.label}>{t('journey.start')}</Text>
          </View>
        </TouchableRipple>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  // Bottom right: the map's own attribution sits bottom left.
  dock: {
    position: 'absolute', left: tokens.spacing.md, right: tokens.spacing.md, bottom: tokens.spacing.md,
    alignItems: 'flex-end', gap: tokens.spacing.xs,
  },
  pill: {
    borderRadius: tokens.radii.pill, overflow: 'hidden', backgroundColor: palette.navy,
    borderWidth: 2, borderColor: palette.surface, ...tokens.shadows.lift,
  },
  disabled: { opacity: 0.6 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 6, padding: 4, paddingRight: 14 },
  go: {
    width: 30, height: 30, borderRadius: 15, backgroundColor: palette.coral, alignItems: 'center', justifyContent: 'center',
  },
  label: { color: palette.onNavy, fontWeight: '700' },
  problem: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 12, paddingVertical: 8,
    borderRadius: tokens.radii.md, backgroundColor: palette.surface, ...tokens.shadows.card,
  },
  problemText: { flexShrink: 1, color: palette.text },
});
