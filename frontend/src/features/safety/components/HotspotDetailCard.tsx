import { useTranslation } from 'react-i18next';
import { ScrollView, StyleSheet, View } from 'react-native';
import { Icon, IconButton, Text } from 'react-native-paper';

import type { Hotspot } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { confidenceLabelKey, hotspotIssues } from '../constants/issueTypes';
import { displayFont, palette } from '../constants/palette';

interface HotspotDetailCardProps {
  hotspot: Hotspot;
  windowDays: number;
  onClose: () => void;
}

// What was reported in the tapped area, shown on the map itself: a coral header
// with the count, the kinds of report as pills, then a few short facts.
export function HotspotDetailCard({ hotspot, windowDays, onClose }: HotspotDetailCardProps) {
  const { t } = useTranslation('safety');
  const issues = hotspotIssues(hotspot);
  const facts = [
    { icon: 'calendar-clock', text: t('map.recency', { days: hotspot.mostRecentReportDaysAgo }) },
    ...(hotspot.peakTimePeriod
      ? [{ icon: 'clock-outline', text: t('map.peakTime', { bucket: t(`timePeriod.${hotspot.peakTimePeriod}`) }) }]
      : []),
    { icon: 'chart-bar', text: t(`evidence.${hotspot.evidenceLevel}`) },
    { icon: 'robot-outline', text: t(confidenceLabelKey(hotspot.meanConfidence)) },
  ];

  return (
    <View style={styles.card} testID="area-card">
      <View style={styles.header}>
        <View style={styles.count}>
          <Text variant="titleMedium" style={styles.countNumber}>{hotspot.reportCount}</Text>
        </View>
        <View style={styles.flex}>
          <Text variant="titleSmall" style={styles.title} accessibilityRole="header" numberOfLines={1}>
            {hotspot.areaName ?? t('map.areaTitle')}
          </Text>
          <Text variant="bodySmall" style={styles.text}>
            {t('map.reportCount', { count: hotspot.reportCount, days: windowDays })}
          </Text>
        </View>
        <IconButton icon="close" size={18} iconColor={palette.navy} containerColor={palette.surface}
          accessibilityLabel={t('map.closeArea')} onPress={onClose} style={styles.close} />
      </View>

      <ScrollView style={styles.scroll} contentContainerStyle={styles.body} nestedScrollEnabled>
        {issues.length > 0 ? (
          <View style={styles.issues}>
            {issues.map((issue) => (
              <View key={issue.key} style={styles.issue}>
                <Icon source={issue.icon} size={14} color={issue.color} />
                <Text variant="labelSmall" style={styles.text}>{t(issue.labelKey)}</Text>
              </View>
            ))}
          </View>
        ) : null}

        {facts.map((fact) => (
          <View key={fact.icon} style={styles.fact}>
            <Icon source={fact.icon} size={14} color={palette.mintDeep} />
            <Text variant="bodySmall" style={[styles.text, styles.flex]}>{fact.text}</Text>
          </View>
        ))}

        {/* Stated here too; a single area must not read as fact. */}
        <Text variant="bodySmall" style={styles.muted}>{t('map.areaApproximate')}</Text>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    maxHeight: 260, borderRadius: 20, overflow: 'hidden', backgroundColor: palette.surface, ...tokens.shadows.lift,
  },
  header: {
    flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm,
    padding: tokens.spacing.sm, backgroundColor: palette.coralSoft,
  },
  count: {
    width: 40, height: 40, borderRadius: 20, backgroundColor: palette.coral, alignItems: 'center', justifyContent: 'center',
  },
  countNumber: { color: palette.navy, fontWeight: '800' },
  title: { color: palette.navy, fontFamily: displayFont, fontWeight: '600', fontSize: 16 },
  close: { margin: 0 },
  scroll: { flexGrow: 0 },
  body: { padding: tokens.spacing.sm, gap: 4 },
  issues: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs, marginBottom: 2 },
  issue: {
    flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 8, paddingVertical: 2,
    borderRadius: tokens.radii.pill, backgroundColor: palette.navySoft,
  },
  fact: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  flex: { flex: 1 },
  text: { color: palette.text },
  muted: { color: palette.muted, marginTop: 2 },
});
