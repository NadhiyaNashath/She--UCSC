import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, Text } from 'react-native-paper';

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
      <Line icon="chart-bar" text={t(`evidence.${result.evidenceLevel}`)} />
      {result.suppressedAreaCount > 0 ? (
        <Line icon="eye-off-outline" text={t('map.suppressed', { count: result.suppressedAreaCount })} />
      ) : null}
      <Line icon="grid" text={t('map.gridNote')} />
      {result.dataSource === 'synthetic' ? <Line icon="flask-outline" text={t('map.syntheticData')} /> : null}
      <Text variant="titleSmall" style={styles.heading}>{t('estimateTitle')}</Text>
      <Text variant="bodyMedium" style={styles.text}>{t('estimateDescription')}</Text>
      <Text variant="bodyMedium" style={styles.text}>{t('map.disclaimer')}</Text>
    </View>
  );
}

// "Few reports" must never read as "safe", so an empty map says so out loud
// instead of hiding it behind a tap.
export function EmptyAreasNotice() {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.empty} testID="empty-areas">
      <Icon source="information-outline" size={20} color={palette.navy} />
      <View style={styles.emptyText}>
        <Text variant="labelLarge" style={styles.heading}>{t('map.emptyTitle')}</Text>
        <Text variant="bodySmall" style={styles.text}>{t('map.emptyDescription')}</Text>
      </View>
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
    flexDirection: 'row', gap: tokens.spacing.sm, padding: tokens.spacing.md,
    borderRadius: tokens.radii.md, backgroundColor: palette.navySoft,
  },
  emptyText: { flex: 1, gap: 2 },
});
