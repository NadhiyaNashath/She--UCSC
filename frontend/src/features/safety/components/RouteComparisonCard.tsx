import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import type { Route, RouteComparisonResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { routeIssues } from '../constants/issueTypes';
import { palette } from '../constants/palette';
import { useRouteAdvice } from '../hooks/useRouteAdvice';
import { EvidenceMeter, InfoRow, Panel, Pill } from './SafetyUi';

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
    <Panel
      title={t('routes.title')}
      subtitle={t(`planner.${comparison.travelMode}`)}
      icon={comparison.travelMode === 'drive' ? 'car' : 'walk'}
      iconTone="navy"
      testID="routes-card"
    >
        {comparison.hotspotDataAvailable ? null : (
          <InfoRow icon="cloud-off-outline" text={t('routes.noHotspotData')} color={palette.coralDeep} />
        )}

        {/* An area around an endpoint cannot be routed away from, so say so
            rather than leaving every route looking unavoidably exposed. */}
        {comparison.originInReportedArea ? (
          <InfoRow icon="map-marker-alert-outline" text={t('routes.originInArea')} color={palette.coralDeep} />
        ) : null}
        {comparison.destinationInReportedArea ? (
          <InfoRow icon="map-marker-alert-outline" text={t('routes.destinationInArea')} color={palette.coralDeep} />
        ) : null}

        {comparison.recommendedRouteId === null && comparison.hotspotDataAvailable ? (
          <View style={styles.notice}>
            <Icon source="information-outline" size={22} color={palette.navy} />
            <View style={styles.noticeText}>
              <Text variant="labelLarge" style={styles.navyText}>{t(`routes.${notice}Title`)}</Text>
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
            <View style={styles.reasonRow}>
              <Icon source="lightbulb-on-outline" size={20} color={palette.navy} />
              <Text variant="titleSmall" style={styles.navyText}>{t('routes.reasonsTitle')}</Text>
            </View>
            {reasons.map((code) => (
              <View key={code} style={styles.reasonRow}>
                <Icon source="check-circle-outline" size={18} color={palette.mintDeep} />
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
          <InfoRow icon="road-variant" text={t('routes.roadNetworkWalking')} />
        ) : null}

        {comparison.usesStreetNetwork ? null : (
          <InfoRow icon="vector-polyline" text={t('routes.approximateGeometry')} />
        )}

        <InfoRow icon="shield-alert-outline" text={t('routes.disclaimer')} />
    </Panel>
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
      <View style={styles.adviceHeader}>
        <View style={styles.adviceIcon}>
          <Icon source="robot-outline" size={20} color={palette.onNavy} />
        </View>
        <Text variant="titleSmall" style={[styles.navyText, styles.flex]}>{t('routes.advice.title')}</Text>
      </View>
      {unavailable ? (
        <Text variant="bodyMedium" style={styles.muted}>{t('routes.advice.unavailable')}</Text>
      ) : advice?.status === 'ready' && advice.advice ? (
        <>
          <Text variant="bodyLarge" style={styles.adviceText}>{advice.advice}</Text>
          {advice.evidenceQuality ? (
            <EvidenceMeter level={advice.evidenceQuality}
              label={t(`routes.advice.evidence.${advice.evidenceQuality}`)} />
          ) : null}
          <View style={styles.reasonRow}>
            <Icon source={advice.source === 'route_risk_agent' ? 'shield-check-outline' : 'file-document-outline'}
              size={16} color={palette.mintDeep} />
            <Text variant="bodySmall" style={[styles.muted, styles.flex]}>
              {t(advice.source === 'route_risk_agent' ? 'routes.advice.agent' : 'routes.advice.template')}
            </Text>
          </View>
        </>
      ) : (
        <View style={styles.reasonRow}>
          <Icon source="dots-horizontal-circle-outline" size={18} color={palette.muted} />
          <Text variant="bodyMedium" style={[styles.muted, styles.flex]}>{t('routes.advice.pending')}</Text>
        </View>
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

  const passes = route.hotspotsPassed;

  return (
    <TouchableRipple
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected }}
      accessibilityLabel={`${label}. ${t('routes.duration', { minutes: minutes(route.durationSeconds) })}`}
      style={[styles.route, selected && styles.routeSelected]}
      borderless={false}
    >
      <View style={styles.routeInner}>
        {/* The same colour as this route's line on the map. */}
        <View style={[styles.stripe, { backgroundColor: selected ? palette.navy : palette.slate }]} />
        <View style={styles.routeContent}>
          <View style={styles.routeHeader}>
            <Text variant="titleSmall" style={styles.routeTitle}>{label}</Text>
            {selected ? <Icon source="check-circle" size={20} color={palette.navy} /> : null}
          </View>

          {/* The recommendation is stated in words, never by colour alone. */}
          {recommended || lowestExposure || clear ? (
            <View style={styles.badges}>
              {recommended ? <Pill tone="navy" icon="star" label={t('routes.recommended')} /> : null}
              {lowestExposure ? <Pill icon="chart-line-variant" label={t('routes.lowestExposure')} /> : null}
              {clear && !recommended ? <Pill tone="mint" icon="map-check-outline" label={t('routes.clearRoute')} /> : null}
            </View>
          ) : null}

          <View style={styles.stats}>
            <Text variant="headlineSmall" style={styles.time}>
              {t('routes.duration', { minutes: minutes(route.durationSeconds) })}
            </Text>
            <Text variant="bodyMedium" style={styles.muted}>
              {t('routes.distance', { km: (route.distanceMeters / 1000).toFixed(1) })}
              {route.extraDurationSeconds > 0
                ? ` · ${t('routes.extraTime', { minutes: minutes(route.extraDurationSeconds) })}`
                : ''}
            </Text>
          </View>

          <Pill tone={passes > 0 ? 'coral' : 'mint'} icon={passes > 0 ? 'map-marker-alert' : 'map-marker-check'}
            label={t('routes.hotspotsPassed', { count: passes })} />

          {clear ? <Text variant="bodySmall" style={styles.muted}>{t('routes.clearRouteNote')}</Text> : null}

          {issues.length > 0 ? (
            <View style={styles.issues}>
              {issues.map((issue) => (
                <View key={issue.key} style={styles.issue}>
                  <Icon source={issue.icon} size={14} color={issue.color} />
                  <Text variant="labelSmall" style={styles.issueText}>{t(issue.labelKey)}</Text>
                </View>
              ))}
            </View>
          ) : (
            <Text variant="bodySmall" style={styles.muted}>{t('routes.noReportedIssues')}</Text>
          )}
        </View>
      </View>
    </TouchableRipple>
  );
}

const styles = StyleSheet.create({
  route: {
    borderWidth: 1, borderColor: palette.border, borderRadius: tokens.radii.md,
    backgroundColor: palette.surface, overflow: 'hidden',
  },
  routeSelected: { borderColor: palette.navy, borderWidth: 2, backgroundColor: palette.navySoft },
  routeInner: { flexDirection: 'row' },
  stripe: { width: 6 },
  routeContent: { flex: 1, gap: tokens.spacing.sm, padding: tokens.spacing.md },
  routeHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  routeTitle: { color: palette.navy, fontWeight: '700', flex: 1 },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs },
  stats: { flexDirection: 'row', alignItems: 'baseline', gap: tokens.spacing.sm, flexWrap: 'wrap' },
  time: { color: palette.navy, fontWeight: '800' },
  issues: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs },
  issue: {
    flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 8, paddingVertical: 3,
    borderRadius: tokens.radii.pill, borderWidth: 1, borderColor: palette.border, backgroundColor: palette.surface,
  },
  issueText: { color: palette.text },
  muted: { color: palette.muted },
  navyText: { color: palette.navy, fontWeight: '700' },
  flex: { flex: 1 },
  notice: {
    flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'flex-start', padding: tokens.spacing.md,
    borderRadius: tokens.radii.md, backgroundColor: palette.navySoft,
  },
  noticeText: { flex: 1, gap: tokens.spacing.xs },
  reasons: {
    gap: tokens.spacing.sm, padding: tokens.spacing.md, borderRadius: tokens.radii.md, backgroundColor: palette.mintSoft,
  },
  reasonRow: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  reasonText: { flex: 1, color: palette.text },
  advice: {
    gap: tokens.spacing.sm, padding: tokens.spacing.md, borderRadius: tokens.radii.md,
    backgroundColor: palette.surface, borderWidth: 1, borderColor: palette.border,
    borderLeftWidth: 5, borderLeftColor: palette.navy,
  },
  adviceHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  adviceIcon: {
    width: 32, height: 32, borderRadius: 16, backgroundColor: palette.navy, alignItems: 'center', justifyContent: 'center',
  },
  adviceText: { color: palette.text },
});
