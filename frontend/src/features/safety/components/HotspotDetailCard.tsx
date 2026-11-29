import { useTranslation } from 'react-i18next';
import { ScrollView, StyleSheet, View } from 'react-native';
import { Icon, IconButton, Text } from 'react-native-paper';

import type { Hotspot } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { hotspotIssues } from '../constants/issueTypes';
import { palette } from '../constants/palette';

interface HotspotDetailCardProps {
  hotspot: Hotspot;
  windowDays: number;
  onClose: () => void;
}

// What was reported in the tapped area, shown on the map itself: a coral header
// with the count, the kinds of report as pills, then when. How areas are drawn
// and how far to trust them is under "About this information".
export function HotspotDetailCard({ hotspot, windowDays, onClose }: HotspotDetailCardProps) {
  const { t } = useTranslation('safety');
  const issues = hotspotIssues(hotspot);
  const days = hotspot.mostRecentReportDaysAgo;
  const facts = [
    { icon: 'calendar-clock', text: days === 0 ? t('map.recencyToday') : t('map.recency', { days }) },
    ...(hotspot.peakTimePeriod
      ? [{ icon: 'clock-outline', text: t('map.peakTime', { bucket: t(`timePeriod.${hotspot.peakTimePeriod}`) }) }]
      : []),
  ];

  return (
    <View style={styles.card} testID="area-card">
      <View style={styles.header}>
        <View style={styles.count}>
          <Text variant="labelLarge" style={styles.countNumber}>{hotspot.reportCount}</Text>
        </View>
        <View style={styles.flex}>
          <Text variant="labelLarge" style={styles.title} accessibilityRole="header" numberOfLines={1}>
            {hotspot.areaName ?? t('map.areaTitle')}
          </Text>
          <Text variant="bodySmall" style={styles.small}>
            {t('map.reportCount', { count: hotspot.reportCount, days: windowDays })}
          </Text>
        </View>
        <IconButton icon="close" size={16} iconColor={palette.navy} containerColor={palette.surface}
          accessibilityLabel={t('map.closeArea')} onPress={onClose} style={styles.close} />
      </View>

      <ScrollView style={styles.scroll} contentContainerStyle={styles.body} nestedScrollEnabled>
        {issues.length > 0 ? (
          <View style={styles.wrap}>
            {issues.map((issue) => (
              <View key={issue.key} style={styles.issue}>
                <Icon source={issue.icon} size={12} color={issue.color} />
                <Text variant="labelSmall" style={styles.text}>{t(issue.labelKey)}</Text>
              </View>
            ))}
          </View>
        ) : null}

        <View style={styles.wrap}>
          {facts.map((fact) => (
            <View key={fact.icon} style={styles.fact}>
              <Icon source={fact.icon} size={12} color={palette.mintDeep} />
              <Text variant="bodySmall" style={styles.small}>{fact.text}</Text>
            </View>
          ))}
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    maxHeight: 180, borderRadius: 16, overflow: 'hidden', backgroundColor: palette.surface, ...tokens.shadows.lift,
  },
  header: {
    flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm,
    paddingHorizontal: 10, paddingVertical: 6, backgroundColor: palette.coralSoft,
  },
  count: {
    width: 30, height: 30, borderRadius: 15, backgroundColor: palette.coral, alignItems: 'center', justifyContent: 'center',
  },
  countNumber: { color: palette.navy, fontWeight: '800' },
  title: { color: palette.navy, fontWeight: '700' },
  close: { margin: 0, width: 28, height: 28 },
  scroll: { flexGrow: 0 },
  body: { paddingHorizontal: 10, paddingVertical: 8, gap: 6 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', columnGap: tokens.spacing.sm, rowGap: 4 },
  issue: {
    flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 8, paddingVertical: 1,
    borderRadius: tokens.radii.pill, backgroundColor: palette.navySoft,
  },
  fact: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  flex: { flex: 1 },
  text: { color: palette.text },
  small: { color: palette.text, fontSize: 12, lineHeight: 16 },
});
