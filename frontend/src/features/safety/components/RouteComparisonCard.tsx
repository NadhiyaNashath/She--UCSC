import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Chip, Icon, Text, TouchableRipple } from 'react-native-paper';

import type { Route, RouteComparisonResult } from '../../../services/contracts';
import { SectionCard } from '../../../shared/components/SectionCard';
import { tokens } from '../../../shared/theme/tokens';
import { routeIssues } from '../constants/issueTypes';
import { useRouteAdvice } from '../hooks/useRouteAdvice';

// Codes with their own sentence here. Endpoint and geometry codes already have
// dedicated notices below, so they are not repeated as reasons.
const REASONS = [
  'recommended_lower_exposure', 'fastest_already_clear', 'no_better_route',
  'clear_route_available', 'no_reported_areas_nearby',
] as const;

interface RouteComparisonCardProps {
  comparison: RouteComparisonResult;
  selectedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
}

function minutes(seconds: number) {
  return Math.max(1, Math.round(seconds / 60));
}

export function RouteComparisonCard({
  comparison,
  selectedRouteId,
  onSelectRoute,
}: RouteComparisonCardProps) {
  const { t } = useTranslation('safety');

  // No recommendation arrives for three different reasons, and they need
  // different answers: nothing was reported on these routes; every route
  // passes one and no way round was found; or a detour was not worth the time.
  const quickest = comparison.routes.reduce(
    (best, route) => (route.durationSeconds < best.durationSeconds ? route : best), comparison.routes[0]);
  const nothingToAvoid = quickest.hotspotsPassed === 0 || comparison.reasonCodes.includes('fastest_already_clear');
  const notice = nothingToAvoid ? 'nothingToAvoid' : comparison.clearRouteId === null ? 'noClearRoute' : 'noAlternative';
  const reasons = REASONS.filter((code) => comparison.reasonCodes.includes(code));

  return (
    <SectionCard
      title={t('routes.title')}
      subtitle={t(`planner.${comparison.travelMode}`)}
      icon={comparison.travelMode === 'drive' ? 'car' : 'walk'}
      testID="routes-card"
    >
        {comparison.hotspotDataAvailable ? null : (
          <Text variant="bodyMedium" style={styles.muted}>{t('routes.noHotspotData')}</Text>
        )}

        {/* An area around an endpoint cannot be routed away from, so say so
            rather than leaving every route looking unavoidably exposed. */}
        {comparison.originInReportedArea ? (
          <Text variant="bodyMedium" style={styles.muted}>{t('routes.originInArea')}</Text>
        ) : null}
        {comparison.destinationInReportedArea ? (
          <Text variant="bodyMedium" style={styles.muted}>{t('routes.destinationInArea')}</Text>
        ) : null}

        {comparison.recommendedRouteId === null && comparison.hotspotDataAvailable ? (
          <View style={styles.notice}>
            <Icon source="information-outline" size={20} color={tokens.colors.status.info} />
            <View style={styles.noticeText}>
              <Text variant="labelLarge">{t(`routes.${notice}Title`)}</Text>
              <Text variant="bodyMedium" style={styles.muted}>
                {t(`routes.${notice}Description`)}
              </Text>
            </View>
          </View>
        ) : null}

        {comparison.routes.map((route) => (
          <RouteRow
            key={route.id}
            route={route}
            selected={route.id === selectedRouteId}
            recommended={route.id === comparison.recommendedRouteId}
            // Marked even without a recommendation, so there is always a
            // route to act on rather than only "nothing qualified".
            lowestExposure={
              comparison.recommendedRouteId === null &&
              comparison.clearRouteId === null &&
              route.id === comparison.lowestExposureRouteId &&
              comparison.routes.length > 1
            }
            // A route through nothing at all, however long it takes.
            clear={route.id === comparison.clearRouteId}
            onPress={() => onSelectRoute(route.id)}
          />
        ))}

        {/* The reasoning, built from tool output and shown in her language. */}
        {reasons.length > 0 ? (
          <View style={styles.reasons} testID="route-reasons">
            <Text variant="labelLarge">{t('routes.reasonsTitle')}</Text>
            {reasons.map((code) => (
              <View key={code} style={styles.reasonRow}>
                <Icon source="circle-small" size={20} color={tokens.colors.textSecondary} />
                <Text variant="bodyMedium" style={styles.reasonText}>{t(`routes.reasons.${code}`)}</Text>
              </View>
            ))}
          </View>
        ) : null}

        <RouteAdvicePanel caseId={comparison.advice.caseId} initialStatus={comparison.advice.status} />

        {/* The routing service has no pedestrian profile, so a walking path
            follows the road network. Said plainly. */}
        {comparison.usesStreetNetwork && !comparison.pedestrianProfileAvailable
        && comparison.travelMode === 'walk' ? (
          <Text variant="bodyMedium" style={styles.disclaimer}>
            {t('routes.roadNetworkWalking')}
          </Text>
        ) : null}

        {comparison.usesStreetNetwork ? null : (
          <Text variant="bodyMedium" style={styles.disclaimer}>
            {t('routes.approximateGeometry')}
          </Text>
        )}

        <Text variant="bodyMedium" style={styles.disclaimer}>
          {t('routes.disclaimer')}
        </Text>
    </SectionCard>
  );
}

// AI output is labelled as an estimate and kept apart from the tool reasoning.
// It arrives in the language on screen: Route Risk drafts in it and Integrity
// audits it there, falling back to a localised template.
function RouteAdvicePanel({ caseId, initialStatus }: { caseId: string; initialStatus: 'pending' | 'unavailable' }) {
  const { t } = useTranslation('safety');
  const { query, timedOut } = useRouteAdvice(caseId, initialStatus);
  const advice = query.data;
  const unavailable = initialStatus === 'unavailable' || query.isError || timedOut || advice?.status === 'unavailable';

  return (
    <View style={styles.advice} testID="route-advice">
      <View style={styles.reasonRow}>
        <Icon source="robot-outline" size={20} color={tokens.colors.primaryDark} />
        <Text variant="labelLarge">{t('routes.advice.title')}</Text>
      </View>
      {unavailable ? (
        <Text variant="bodyMedium" style={styles.muted}>{t('routes.advice.unavailable')}</Text>
      ) : advice?.status === 'ready' && advice.advice ? (
        <>
          <Text variant="bodyMedium">{advice.advice}</Text>
          <Text variant="bodySmall" style={styles.muted}>
            {t(advice.source === 'route_risk_agent' ? 'routes.advice.agent' : 'routes.advice.template')}
          </Text>
        </>
      ) : (
        <Text variant="bodyMedium" style={styles.muted}>{t('routes.advice.pending')}</Text>
      )}
    </View>
  );
}

interface RouteRowProps {
  route: Route;
  selected: boolean;
  recommended: boolean;
  lowestExposure: boolean;
  clear: boolean;
  onPress: () => void;
}

function RouteRow({
  route,
  selected,
  recommended,
  lowestExposure,
  clear,
  onPress,
}: RouteRowProps) {
  const { t } = useTranslation('safety');
  const label = t(`routes.role.${route.role}`);
  const issues = routeIssues(route);

  return (
    <TouchableRipple
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected }}
      accessibilityLabel={`${label}. ${t('routes.duration', { minutes: minutes(route.durationSeconds) })}`}
      style={[styles.route, selected && styles.routeSelected]}
    >
      <View style={styles.routeContent}>
        <View style={styles.routeHeader}>
          <Text variant="labelLarge" style={styles.routeTitle}>{label}</Text>
          {/* The recommendation is stated in words, never by colour alone. */}
          {recommended ? <Chip compact icon="shield-check-outline">{t('routes.recommended')}</Chip> : null}
          {lowestExposure ? (
            <Chip compact icon="chart-line-variant">{t('routes.lowestExposure')}</Chip>
          ) : null}
          {clear && !recommended ? (
            <Chip compact icon="shield-outline">{t('routes.clearRoute')}</Chip>
          ) : null}
        </View>

        <Text variant="bodyMedium">
          {t('routes.duration', { minutes: minutes(route.durationSeconds) })}
          {route.extraDurationSeconds > 0
            ? ` · ${t('routes.extraTime', { minutes: minutes(route.extraDurationSeconds) })}`
            : ''}
        </Text>

        <Text variant="bodyMedium" style={styles.muted}>
          {t('routes.hotspotsPassed', { count: route.hotspotsPassed })}
        </Text>

        {clear ? (
          <Text variant="bodySmall" style={styles.muted}>{t('routes.clearRouteNote')}</Text>
        ) : null}

        {issues.length > 0 ? (
          <View style={styles.issues}>
            {issues.map((issue) => (
              <Chip key={issue.key} compact icon={issue.icon} style={styles.issueChip}>
                {t(issue.labelKey)}
              </Chip>
            ))}
          </View>
        ) : (
          <Text variant="bodyMedium" style={styles.muted}>{t('routes.noReportedIssues')}</Text>
        )}
      </View>
    </TouchableRipple>
  );
}

const styles = StyleSheet.create({
  route: {
    borderWidth: 1,
    borderColor: tokens.colors.border,
    borderRadius: tokens.radii.sm,
    padding: tokens.spacing.md,
  },
  routeSelected: { borderColor: tokens.colors.primaryDark, borderWidth: 2 },
  routeContent: { gap: tokens.spacing.xs },
  routeHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm, flexWrap: 'wrap' },
  routeTitle: { color: tokens.colors.primaryDark, flexShrink: 1 },
  issues: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs, marginTop: tokens.spacing.xs },
  issueChip: { backgroundColor: tokens.colors.screenBackground },
  muted: { color: tokens.colors.textSecondary },
  notice: { flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'flex-start' },
  noticeText: { flex: 1, gap: tokens.spacing.xs },
  reasons: { gap: tokens.spacing.xs },
  reasonRow: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.xs },
  reasonText: { flex: 1 },
  advice: {
    gap: tokens.spacing.xs, padding: tokens.spacing.md, borderRadius: tokens.radii.sm,
    borderWidth: 1, borderColor: tokens.colors.border, borderStyle: 'dashed',
  },
  disclaimer: { color: tokens.colors.textSecondary },
});
