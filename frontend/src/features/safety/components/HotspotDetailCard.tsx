import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, IconButton, Text } from 'react-native-paper';

import type { Hotspot } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { confidenceLabelKey, hotspotIssues } from '../constants/issueTypes';
import { palette } from '../constants/palette';
import { InfoRow, Panel } from './SafetyUi';

interface HotspotDetailCardProps {
  hotspot: Hotspot;
  windowDays: number;
  onClose?: () => void;
}

export function HotspotDetailCard({ hotspot, windowDays, onClose }: HotspotDetailCardProps) {
  const { t } = useTranslation('safety');
  const count = t('map.reportCount', { count: hotspot.reportCount, days: windowDays });

  return (
    <Panel
      title={hotspot.areaName ?? t('map.areaTitle')}
      subtitle={count}
      icon="map-marker-alert-outline"
      iconTone="coral"
      testID="area-card"
      style={styles.card}
      right={onClose ? (
        <IconButton icon="close" size={20} iconColor={palette.muted} accessibilityLabel={t('map.closeArea')}
          onPress={onClose} style={styles.close} />
      ) : undefined}
    >
      <View style={styles.summary}>
        <View style={styles.count}>
          <Text variant="headlineMedium" style={styles.countNumber}>{hotspot.reportCount}</Text>
        </View>
        <Text variant="bodyLarge" style={styles.countText}>{count}</Text>
      </View>

      {hotspotIssues(hotspot).length > 0 ? (
        <View style={styles.issues}>
          {hotspotIssues(hotspot).map((issue) => (
            <View key={issue.key} style={styles.issue}>
              <Icon source={issue.icon} size={16} color={issue.color} />
              <Text variant="labelMedium" style={styles.issueText}>{t(issue.labelKey)}</Text>
            </View>
          ))}
        </View>
      ) : null}

      <View style={styles.facts}>
        <InfoRow icon="calendar-clock" text={t('map.recency', { days: hotspot.mostRecentReportDaysAgo })} />
        {hotspot.peakTimePeriod ? (
          <InfoRow icon="clock-outline"
            text={t('map.peakTime', { bucket: t(`timePeriod.${hotspot.peakTimePeriod}`) })} />
        ) : null}
        <InfoRow icon="chart-bar" text={t(`evidence.${hotspot.evidenceLevel}`)} />
        <InfoRow icon="robot-outline" text={t(confidenceLabelKey(hotspot.meanConfidence))} />
      </View>

      {/* Stated on the detail view too; a single area must not read as fact. */}
      <InfoRow icon="information-outline" text={t('map.areaApproximate')} />
    </Panel>
  );
}

const styles = StyleSheet.create({
  card: { borderTopWidth: 5, borderTopColor: palette.coral },
  close: { margin: 0 },
  summary: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.md },
  count: {
    minWidth: 56, height: 56, borderRadius: 28, paddingHorizontal: tokens.spacing.sm,
    backgroundColor: palette.coralSoft, borderWidth: 2, borderColor: palette.coralDeep,
    alignItems: 'center', justifyContent: 'center',
  },
  countNumber: { color: palette.navy, fontWeight: '800' },
  countText: { flex: 1, color: palette.text },
  issues: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs },
  issue: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 5,
    borderRadius: tokens.radii.pill, backgroundColor: palette.navySoft,
  },
  issueText: { color: palette.text },
  facts: { gap: tokens.spacing.sm, padding: tokens.spacing.md, borderRadius: tokens.radii.md, backgroundColor: palette.mintSoft },
});
