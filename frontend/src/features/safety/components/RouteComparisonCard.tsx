import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import type { Route, RouteComparisonResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { routeIssues } from '../constants/issueTypes';
import { displayFont, palette } from '../constants/palette';
import { useRouteAdvice } from '../hooks/useRouteAdvice';
import { RouteCarousel } from './RouteCarousel';
import { Disclosure, EvidenceMeter, InfoRow, Panel, Pill } from './SafetyUi';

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
  // Called when the advice names the route it recommends.
  onRecommendation?: (routeId: string) => void;
}

function minutes(seconds: number) {
  return Math.max(1, Math.round(seconds / 60));
}

export function RouteComparisonCard({
  comparison,
  selectedRouteId,
  onSelectRoute,
  onRecommendation,
}: RouteComparisonCardProps) {
  const { t } = useTranslation('safety');
  const [showWhy, setShowWhy] = useState(false);
  // The agent's pick arrives with its advice and replaces the rules' suggestion,
  // so the label, the advice and the selected card never disagree.
  const adviceState = useRouteAdvice(comparison.advice.caseId, comparison.advice.status);
  const ready = adviceState.query.data?.status === 'ready' ? adviceState.query.data : null;
  const picked = comparison.routes.find((route) => route.id === ready?.recommendedRouteId)?.id ?? null;
  const recommendedId = picked ?? comparison.recommendedRouteId;
  useEffect(() => {
    if (picked) onRecommendation?.(picked);
  }, [onRecommendation, picked]);

  // No recommendation arrives for three different reasons, and they need
  // different answers: nothing was reported on these routes; every route
  // passes one and no way round was found; or a detour was not worth the time.
  const quickest = comparison.routes.reduce(
    (best, route) => (route.durationSeconds < best.durationSeconds ? route : best), comparison.routes[0]);
  const nothingToAvoid = quickest.hotspotsPassed === 0 || comparison.reasonCodes.includes('fastest_already_clear');
  const notice = nothingToAvoid ? 'nothingToAvoid' : comparison.clearRouteId === null ? 'noClearRoute' : 'noAlternative';
  // Swiped through from the fastest to the slowest.
  const byTime = [...comparison.routes].sort((a, b) => a.durationSeconds - b.durationSeconds);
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

        {/* Nothing reported on these routes needs no box of its own: the line at
            the foot says what that does and does not mean. */}
        {recommendedId === null && comparison.hotspotDataAvailable && !nothingToAvoid ? (
          <View style={styles.notice}>
            <Icon source="information-outline" size={22} color={palette.navy} />
            <View style={styles.noticeText}>
              <Text variant="labelLarge" style={styles.navyText}>{t(`routes.${notice}Title`)}</Text>
              <Text variant="bodySmall" style={styles.muted}>
                {t(`routes.${notice}Description`)}
              </Text>
            </View>
          </View>
        ) : null}

        <RouteCarousel ids={byTime.map((route) => route.id)} selectedId={selectedRouteId}
          onSelect={onSelectRoute}>
          {byTime.map((route) => (
            <RouteRow
              key={route.id}
              route={route}
              selected={route.id === selectedRouteId}
              recommended={route.id === recommendedId}
              // Marked even without a recommendation, so there is always a
              // route to act on rather than only "nothing qualified".
              lowestExposure={
                recommendedId === null &&
                comparison.clearRouteId === null &&
                route.id === comparison.lowestExposureRouteId &&
                comparison.routes.length > 1 &&
                // "Fewest of these" says nothing when none of them passes any.
                !nothingToAvoid
              }
              // A route through nothing at all, however long it takes.
              clear={route.id === comparison.clearRouteId}
              onPress={() => onSelectRoute(route.id)}
            />
          ))}
        </RouteCarousel>

        <RouteAdvicePanel
          initialStatus={comparison.advice.status}
          state={adviceState}
          route={comparison.routes.find((route) => route.id === (recommendedId
            ?? comparison.lowestExposureRouteId)) ?? quickest}
          suggested={recommendedId !== null}
        />

        {/* Why: the tool reasoning and the routing caveats, one tap away. */}
        <Disclosure label={t('routes.reasonsTitle')} icon="lightbulb-on-outline" open={showWhy}
          onToggle={() => setShowWhy((open) => !open)}>
        {/* The reasoning, built from tool output and shown in her language. */}
        {reasons.length > 0 ? (
          <View style={styles.reasons} testID="route-reasons">
            {reasons.map((code) => (
              <View key={code} style={styles.reasonRow}>
                <Icon source="check-circle-outline" size={18} color={palette.mintDeep} />
                <Text variant="bodyMedium" style={styles.reasonText}>{t(`routes.reasons.${code}`)}</Text>
              </View>
            ))}
          </View>
        ) : null}

        {/* The routing service has no pedestrian profile, so a walking path
            follows the road network. Said plainly. */}
        {comparison.usesStreetNetwork && !comparison.pedestrianProfileAvailable
        && comparison.travelMode === 'walk' ? (
          <InfoRow icon="road-variant" text={t('routes.roadNetworkWalking')} />
        ) : null}

        {comparison.usesStreetNetwork ? null : (
          <InfoRow icon="vector-polyline" text={t('routes.approximateGeometry')} />
        )}

        </Disclosure>

        <InfoRow icon="shield-alert-outline" text={t('routes.disclaimer')} />
    </Panel>
  );
}

// The advice as a ticket, like the report ticket on the web: the route facts
// on top, a perforated tear, then the AI's reading below, stamped as an
// estimate. The layout itself says these are two different things. The advice
// arrives in the language on screen: Route Risk drafts in it and Integrity
// audits it there, falling back to a localised template.
function RouteAdvicePanel({ state, initialStatus, route, suggested }: {
  state: ReturnType<typeof useRouteAdvice>; initialStatus: 'pending' | 'unavailable'; route: Route; suggested: boolean;
}) {
  const { t } = useTranslation('safety');
  const { query, timedOut } = state;
  const advice = query.data;
  const unavailable = initialStatus === 'unavailable' || query.isError || timedOut || advice?.status === 'unavailable';

  return (
    <View style={styles.ticket} testID="route-advice">
      <View style={styles.ticketTop}>
        <Text variant="labelSmall" style={styles.kicker}>
          {t(suggested ? 'routes.advice.basedOnSuggested' : 'routes.advice.basedOn')}
        </Text>
        <View style={styles.stats}>
          <Text variant="titleMedium" style={styles.time}>
            {t('routes.duration', { minutes: minutes(route.durationSeconds) })}
          </Text>
          <Text variant="bodyMedium" style={styles.muted}>
            {t('routes.hotspotsPassed', { count: route.hotspotsPassed })}
          </Text>
        </View>
      </View>

      {/* The tear: notches cut from each side, joined by a dashed line. */}
      <View style={styles.tear}>
        <View style={[styles.half, styles.halfTop]} />
        <View style={[styles.half, styles.halfBottom]} />
        <View style={[styles.notch, styles.notchLeft]} />
        <View style={styles.perforation} />
        <View style={[styles.notch, styles.notchRight]} />
      </View>

      <View style={styles.ticketBottom}>
      <View style={styles.adviceHeader}>
        <Icon source="robot-outline" size={20} color={palette.navy} />
        <Text variant="titleSmall" style={[styles.navyText, styles.flex]}>{t(advice?.pickedBy === 'rules' ? 'routes.advice.rulesTitle' : 'routes.advice.title')}
        </Text>
        {/* Decorative restatement of the estimate label in the title. */}
        <View style={styles.stamp} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
          <Text style={styles.stampText}>{t('routes.advice.stamp')}</Text>
        </View>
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
              {/* Said plainly when no AI model chose or worded it. */}
              {t(advice.source !== 'route_risk_agent' ? 'routes.advice.template'
                : advice.pickedBy === 'rules' ? 'routes.advice.rules' : 'routes.advice.agent')}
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
        <View style={styles.routeContent}>
          <View style={styles.routeHeader}>
            <Text variant="labelMedium" style={[styles.kicker, styles.flex]}>{label}</Text>
            {selected ? <Icon source="check-circle" size={20} color={palette.navy} /> : null}
          </View>

          <View style={styles.stats}>
            <Text variant="titleMedium" style={styles.time}>
              {t('routes.duration', { minutes: minutes(route.durationSeconds) })}
            </Text>
            <Text variant="bodySmall" style={styles.muted}>
              {t('routes.distance', { km: (route.distanceMeters / 1000).toFixed(1) })}
              {route.extraDurationSeconds > 0
                ? ` · ${t('routes.extraTime', { minutes: minutes(route.extraDurationSeconds) })}`
                : ''}
            </Text>
          </View>

          {/* The recommendation is stated in words, never by colour alone. */}
          <View style={styles.badges}>
            {recommended ? <Pill tone="accent" icon="shield-check" label={t('routes.recommended')} /> : null}
            {lowestExposure ? <Pill icon="chart-line-variant" label={t('routes.lowestExposure')} /> : null}
            {clear && !recommended ? <Pill tone="mint" icon="map-check-outline" label={t('routes.clearRoute')} /> : null}
            <Pill tone={passes > 0 ? 'coral' : 'mint'} icon={passes > 0 ? 'map-marker-alert' : 'map-marker-check'}
              label={t('routes.hotspotsPassed', { count: passes })} />
          </View>

          {clear ? <Text variant="bodySmall" style={styles.muted}>{t('routes.clearRouteNote')}</Text> : null}

          {/* The issue breakdown only for the route in focus, so the list stays scannable. */}
          {!selected ? null : issues.length > 0 ? (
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
    flexGrow: 1, borderWidth: 1, borderColor: palette.border, borderRadius: tokens.radii.md,
    backgroundColor: palette.surface, overflow: 'hidden',
  },
  routeSelected: { borderColor: palette.navy, borderWidth: 2, backgroundColor: palette.navySoft },
  routeInner: { flexDirection: 'row' },
  routeContent: { flex: 1, gap: tokens.spacing.xs, paddingVertical: tokens.spacing.sm, paddingHorizontal: tokens.spacing.md },
  routeHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs },
  stats: { flexDirection: 'row', alignItems: 'baseline', gap: tokens.spacing.sm, flexWrap: 'wrap' },
  time: { color: palette.navy, fontFamily: displayFont, fontWeight: '600' },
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
  reasons: { gap: tokens.spacing.sm },
  reasonRow: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  reasonText: { flex: 1, color: palette.text },
  ticket: { borderRadius: tokens.radii.md },
  ticketTop: {
    gap: 2, padding: tokens.spacing.md, paddingBottom: tokens.spacing.sm, backgroundColor: palette.navySoft,
    borderTopLeftRadius: tokens.radii.md, borderTopRightRadius: tokens.radii.md,
  },
  ticketBottom: {
    gap: tokens.spacing.sm, padding: tokens.spacing.md, paddingTop: tokens.spacing.sm, backgroundColor: palette.mintSoft,
    borderBottomLeftRadius: tokens.radii.md, borderBottomRightRadius: tokens.radii.md,
  },
  tear: { height: 24, flexDirection: 'row', alignItems: 'center', overflow: 'hidden' },
  perforation: {
    flex: 1, height: 0, borderTopWidth: 2, borderStyle: 'dashed', borderColor: palette.border, marginHorizontal: 14,
  },
  // Notches take the screen's own colour, so they read as cut out.
  notch: { position: 'absolute', width: 24, height: 24, borderRadius: 12, backgroundColor: palette.screen },
  half: { position: 'absolute', left: 0, right: 0, height: 12 },
  halfTop: { top: 0, backgroundColor: palette.navySoft },
  halfBottom: { bottom: 0, backgroundColor: palette.mintSoft },
  notchLeft: { left: -12 },
  notchRight: { right: -12 },
  stamp: {
    transform: [{ rotate: '-6deg' }], borderWidth: 2, borderColor: palette.coral, borderRadius: 6,
    paddingHorizontal: 6, paddingVertical: 1, backgroundColor: 'rgba(255,255,255,0.7)',
  },
  stampText: { color: palette.navy, fontSize: 10, fontWeight: '800', letterSpacing: 1.2, textTransform: 'uppercase' },
  kicker: { color: palette.muted, fontWeight: '700', letterSpacing: 0.8, textTransform: 'uppercase' },
  adviceHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  adviceText: { color: palette.text },
});
