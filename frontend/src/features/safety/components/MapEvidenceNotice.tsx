import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button, Icon, Text } from 'react-native-paper';

import type { HotspotsResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// Only what a traveller needs: what the areas and routes can and cannot tell
// them, and what happens to a shared journey.
export function MapEvidenceNotice({ result, walkingFollowsRoads = false }: {
  result: HotspotsResult;
  // The compared walking routes use roads: there is no footpath routing.
  walkingFollowsRoads?: boolean;
}) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.content} testID="evidence-card">
      <Text variant="titleSmall" style={styles.heading} accessibilityRole="header">{t('map.areasTitle')}</Text>
      {/* The numbers come with the data, so the sentence never drifts from the rule. */}
      <Line icon="map-marker-radius-outline" text={t('map.legendDescription', {
        reports: result.minReportsPerHotspot, days: result.windowDays,
      })} />
      <Line icon="information-outline" text={t('map.blankNote')} />
      {result.dataSource === 'synthetic' ? <Line icon="flask-outline" text={t('map.syntheticData')} /> : null}
      <Text variant="titleSmall" style={styles.heading} accessibilityRole="header">{t('map.routesTitle')}</Text>
      <Line icon="directions" text={t('routes.disclaimer')} />
      <Line icon="shield-check-outline" text={t('routes.adviceChecked')} />
      {walkingFollowsRoads ? <Line icon="walk" text={t('routes.roadNetworkWalking')} /> : null}
      {/* The journey's privacy and sharing terms live here, not on the live card. */}
      <Text variant="titleSmall" style={styles.heading} accessibilityRole="header">{t('map.privacyTitle')}</Text>
      <Line icon="lock-outline" text={t('journey.privacyNote')} />
      <Line icon="access-point" text={t('journey.shareSees')} />
      <Line icon="delete-outline" text={t('journey.shareDeleted')} />
      <Line icon="link-variant-off" text={t('journey.shareExpiry')} />
      <Line icon="check-circle-outline" text={t('journey.shareArrival')} />
    </View>
  );
}

// An empty map must never read as "safe", so it says so in one line, with the
// way to widen the time filter beside it.
export function EmptyAreasNotice({ onShowAnyTime }: { onShowAnyTime?: () => void }) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.empty} testID="empty-areas">
      <Icon source="information-outline" size={18} color={palette.navy} />
      <Text variant="bodySmall" style={styles.emptyText}>{t('map.emptyShort')}</Text>
      {onShowAnyTime ? (
        <Button mode="text" compact textColor={palette.navy} onPress={onShowAnyTime}>
          {t('map.showAnyTime')}
        </Button>
      ) : null}
    </View>
  );
}

function Line({ icon, text }: { icon: string; text: string }) {
  return (
    <View style={styles.line}>
      <Icon source={icon} size={16} color={palette.navy} />
      <Text variant="bodyMedium" style={[styles.text, styles.flex]}>{text}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  content: { gap: tokens.spacing.sm },
  heading: { color: palette.navy, fontWeight: '700', marginTop: tokens.spacing.xs },
  text: { color: palette.text },
  line: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  flex: { flex: 1 },
  empty: {
    flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm, paddingVertical: tokens.spacing.xs,
    paddingHorizontal: tokens.spacing.sm, borderRadius: tokens.radii.md, backgroundColor: palette.navySoft,
  },
  emptyText: { flex: 1, color: palette.navy },
});
