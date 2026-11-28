import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button, Icon, Text } from 'react-native-paper';

import type { HotspotsResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// What the areas mean and where the data stops. Every sentence is chosen from
// the hotspots response (evidence level, hidden areas, demo data); only the
// wording itself lives in the locale files.
export function MapEvidenceNotice({ result }: { result: HotspotsResult }) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.content} testID="evidence-card">
      <Text variant="titleSmall" style={styles.heading}>{t('map.legendTitle')}</Text>
      <Text variant="bodyMedium" style={styles.text}>{t('map.legendDescription')}</Text>
      <Text variant="bodyMedium" style={styles.text}>{t('map.blankNote')}</Text>
      <Line icon="chart-bar" text={t(`evidence.${result.evidenceLevel}`)} />
      {result.suppressedAreaCount > 0 ? (
        <Line icon="eye-off-outline" text={t('map.suppressed', { count: result.suppressedAreaCount })} />
      ) : null}
      <Line icon="grid" text={t('map.gridNote')} />
      {result.dataSource === 'synthetic' ? <Line icon="flask-outline" text={t('map.syntheticData')} /> : null}
      <Text variant="titleSmall" style={styles.heading}>{t('estimateTitle')}</Text>
      <Text variant="bodyMedium" style={styles.text}>{t('estimateDescription')}</Text>
      <Text variant="bodyMedium" style={styles.text}>{t('map.disclaimer')}</Text>
      <Text variant="bodyMedium" style={styles.text}>{t('routes.disclaimer')}</Text>
      {/* The journey's privacy and sharing terms live here, not on the live card. */}
      <Text variant="titleSmall" style={styles.heading}>{t('map.privacyTitle')}</Text>
      <Line icon="lock-outline" text={t('journey.privacyNote')} />
      <Line icon="link-variant-off" text={t('journey.shareExpiry')} />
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
