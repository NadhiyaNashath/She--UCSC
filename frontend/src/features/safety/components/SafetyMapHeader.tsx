import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, Text } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

interface SafetyMapHeaderProps {
  areaCount: number | null;
  synthetic: boolean;
}

// The navy banner that opens the tab: what this screen is for, and at a glance
// how many reported areas are on the map and whether they are demo data.
export function SafetyMapHeader({ areaCount, synthetic }: SafetyMapHeaderProps) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.hero} testID="safety-header">
      <View style={styles.row}>
        <View style={styles.logo}>
          <Icon source="map-marker-radius" size={28} color={palette.navy} />
        </View>
        <View style={styles.titles}>
          <Text variant="headlineSmall" style={styles.title} accessibilityRole="header">{t('title')}</Text>
          <Text variant="bodyMedium" style={styles.subtitle}>{t('map.heroSubtitle')}</Text>
        </View>
      </View>
      <View style={styles.badges}>
        {areaCount !== null ? (
          <View style={styles.badge}>
            <View style={styles.areaDot} />
            <Text variant="labelLarge" style={styles.badgeText}>{t('map.areaCount', { count: areaCount })}</Text>
          </View>
        ) : null}
        {synthetic ? (
          <View style={styles.badge}>
            <Icon source="flask-outline" size={16} color={palette.onNavy} />
            <Text variant="labelLarge" style={styles.badgeText}>{t('map.demoBadge')}</Text>
          </View>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  hero: {
    backgroundColor: palette.navy, borderRadius: tokens.radii.lg, padding: tokens.spacing.lg,
    gap: tokens.spacing.md, ...tokens.shadows.lift,
  },
  row: { flexDirection: 'row', gap: tokens.spacing.md, alignItems: 'center' },
  logo: {
    width: 52, height: 52, borderRadius: 16, backgroundColor: palette.mintLight,
    alignItems: 'center', justifyContent: 'center',
  },
  titles: { flex: 1, gap: 4 },
  title: { color: palette.onNavy, fontWeight: '700' },
  subtitle: { color: palette.onNavyMuted },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.sm },
  badge: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 12, paddingVertical: 6,
    borderRadius: tokens.radii.pill, backgroundColor: 'rgba(255,255,255,0.12)',
  },
  areaDot: { width: 10, height: 10, borderRadius: 5, backgroundColor: palette.coral },
  badgeText: { color: palette.onNavy },
});
