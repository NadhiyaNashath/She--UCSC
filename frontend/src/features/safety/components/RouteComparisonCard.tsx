import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { ActivityIndicator, Button, Icon, Text } from 'react-native-paper';

import type { Route, RouteAdvice, RouteComparisonResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { usePickedRoute } from '../hooks/usePickedRoute';
import type { useRouteAdvice } from '../hooks/useRouteAdvice';
import { routeDifference } from '../utils/routeDifference';
import { AdviceText } from './AdviceText';
import { AreaPill } from './AreaPill';
import { EvidenceMeter, InfoRow, Pill } from './SafetyUi';

interface RouteComparisonCardProps {
  comparison: RouteComparisonResult;
  // Called when the advice names the route it recommends.
  onRecommendation?: (routeId: string) => void;
  isUpdating?: boolean;
  selectedRouteId: string | null;
  // Asks for the comparison and its advice again.
  onRetry: () => void;
  onSelectRoute: (routeId: string) => void;
}

export function RouteComparisonCard({
  comparison,
  onRecommendation,
  isUpdating = false,
  selectedRouteId,
  onRetry,
  onSelectRoute,
}: RouteComparisonCardProps) {
  const { t } = useTranslation('safety');
  const { adviceState, picked, recommendedId, quickest, nothingToAvoid } = usePickedRoute(comparison);
  const chosen = comparison.routes.find((route) => route.id === selectedRouteId);
  const suggested = comparison.routes.find((route) => route.id === recommendedId);
  useEffect(() => {
    if (picked) onRecommendation?.(picked);
  }, [onRecommendation, picked]);

  // A route avoiding the areas is shown, but needs more time than was chosen.
  const longerClear = comparison.recommendedRouteId === null && comparison.clearRouteId !== null;
  // No recommendation arrives for different reasons, and they need different
  // answers: nothing was reported on these routes; every route passes one and no
  // way round was found; or the way round takes longer than was chosen.
  const notice = longerClear ? 'clearLonger' : nothingToAvoid ? 'nothingToAvoid' : 'noClearRoute';
  // A longer way left out is offered under the map (TripOptions).
  const hidden = comparison.hiddenRoute;

  return (
    // No visible heading: the route cards say what they are. Screen readers
    // still hear the section's name.
    <View style={styles.section} testID="routes-card" accessibilityLabel={t('routes.title')}>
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

        {/* Not shown when nothing was reported, or when a hidden route is
            offered under the map, which says more. */}
        {/* With every route exposed, the support card under the map says this and more. */}
        {!comparison.allRoutesExposed
          && (longerClear || (recommendedId === null && comparison.hotspotDataAvailable && !nothingToAvoid && !hidden)) ? (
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

        {isUpdating ? (
          <View style={styles.reasonRow}>
            <ActivityIndicator size={14} color={palette.navy} />
            <Text variant="bodySmall" style={styles.muted}>{t('routes.extraChoice.updating')}</Text>
          </View>
        ) : null}

        {/* Said where it matters: these lines are not real streets. */}
        {comparison.usesStreetNetwork ? null : (
          <InfoRow icon="vector-polyline" text={t('routes.approximateGeometry')} />
        )}
        {/* The routing service knows the roads, not today's traffic. */}
        {comparison.travelMode === 'drive' && comparison.usesStreetNetwork ? (
          <InfoRow icon="car-clock" text={t('routes.driveNoTraffic')} />
        ) : null}

        {/* What the traveller's own choice gains or costs against the suggestion. */}
        {chosen && suggested && chosen.id !== suggested.id
          ? <Difference picked={chosen} suggested={suggested} /> : null}

        <RouteAdvicePanel
          initialStatus={comparison.advice.status}
          state={adviceState}
          routes={comparison.routes}
          quickest={quickest}
          viewing={chosen}
          onSelectRoute={onSelectRoute}
          onRetry={onRetry}
        />

    </View>
  );
}

// AI output is kept apart from the tool reasoning and stamped as an estimate.
// It arrives in the language on screen: Route Risk drafts in it and Integrity
// audits it there, falling back to a localised template.
function RouteAdvicePanel({ state, initialStatus, routes, quickest, viewing, onSelectRoute, onRetry }: {
  state: ReturnType<typeof useRouteAdvice>; initialStatus: 'pending' | 'unavailable';
  routes: Route[]; quickest: Route; viewing?: Route; onSelectRoute: (routeId: string) => void;
  onRetry: () => void;
}) {
  const { t } = useTranslation('safety');
  const { query, timedOut } = state;
  const advice = query.data;
  const unavailable = initialStatus === 'unavailable' || query.isError || timedOut || advice?.status === 'unavailable';
  const picked = routes.find((route) => route.id === advice?.recommendedRouteId);
  const note = advice ? adviceNote(advice) : null;

  return (
    <View style={styles.advice} testID="route-advice">
      <View style={styles.adviceHeader}>
        <View style={styles.adviceIcon}>
          <Icon source="robot-happy-outline" size={18} color={palette.navy} />
        </View>
        <Text variant="titleSmall" style={[styles.navyText, styles.flex]}>{t('routes.advice.title')}</Text>
        {/* Said once, here: this is an estimate, and whether AI made it. */}
        <Pill tone="mint" label={t(advice?.pickedBy === 'rules' ? 'routes.advice.badgeRules' : 'routes.advice.badgeAi')} />
      </View>
      {unavailable ? (
        <>
          <Text variant="bodyMedium" style={styles.muted}>{t('routes.advice.unavailable')}</Text>
          <RetryButton onPress={onRetry} />
        </>
      ) : advice?.status === 'ready' && advice.advice ? (
        <>
          {/* The advice stays the same whichever route is looked at, so it says
              which one it is about. */}
          {picked ? <AdviceSubject suggested={picked} viewing={viewing} onShow={onSelectRoute} /> : null}
          {/* The suggested route's figures, straight from the route data. */}
          {picked ? <RouteFacts route={picked} quickest={quickest} /> : null}
          <AdviceText advice={advice.advice} leading={advice.source === 'route_risk_agent'}
            routeNames={routes.map((route) => t('routes.number', { n: route.id.replace('route-', '') }))} />
          {/* How much the reports can say. That advice is checked is in "About the map". */}
          {advice.evidenceQuality && advice.evidenceQuality !== 'insufficient' ? (
            <EvidenceMeter level={advice.evidenceQuality}
              label={t(`routes.advice.evidence.${advice.evidenceQuality}`)} />
          ) : null}
          {/* Said plainly when no AI model chose or worded it, and why. */}
          {note ? (
            <>
              <View style={styles.reasonRow}>
                <Icon source="file-document-outline" size={14} color={palette.mintDeep} />
                <Text variant="bodySmall" style={[styles.muted, styles.flex]}>
                  {t(`routes.advice.${note}`)}
                </Text>
              </View>
              {/* With one route, or nothing reported, trying again would say the same. */}
              {note === 'oneRoute' || note === 'nothingReported' ? null : <RetryButton onPress={onRetry} />}
            </>
          ) : null}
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

function AdviceSubject({ suggested, viewing, onShow }: {
  suggested: Route; viewing?: Route; onShow: (routeId: string) => void;
}) {
  const { t } = useTranslation('safety');
  const number = (route: Route) => route.id.replace('route-', '');
  const other = viewing && viewing.id !== suggested.id ? viewing : null;
  return (
    <View style={other ? styles.elsewhere : null} testID="advice-subject" accessibilityLiveRegion="polite">
      <Text variant="labelLarge" style={styles.navyText}>
        {t('routes.advice.about', { n: number(suggested) })}
      </Text>
      {other ? (
        <>
          <Text variant="bodySmall" style={styles.differenceText}>
            {t('routes.advice.viewingOther', { n: number(other) })}
          </Text>
          <Button mode="contained-tonal" compact icon="map-marker-path" buttonColor={palette.mintLight}
            textColor={palette.navy} style={styles.retry} onPress={() => onShow(suggested.id)}>
            {t('routes.advice.show', { n: number(suggested) })}
          </Button>
        </>
      ) : null}
    </View>
  );
}

const FALLBACK_NOTES = {
  single_route: 'oneRoute', nothing_reported: 'nothingReported', ai_unavailable: 'aiUnavailable',
  check_failed: 'template',
} as const;

// The line under advice the AI did not write or choose; null when it did both.
function adviceNote(advice: RouteAdvice) {
  if (advice.fallbackReason) return FALLBACK_NOTES[advice.fallbackReason];
  return advice.source !== 'route_risk_agent' || advice.pickedBy === 'rules' ? 'rules' : null;
}

function RetryButton({ onPress }: { onPress: () => void }) {
  const { t } = useTranslation('safety');
  return (
    <Button mode="contained-tonal" compact icon="refresh" buttonColor={palette.mintLight}
      textColor={palette.navy} style={styles.retry} onPress={onPress}>
      {t('routes.advice.retry')}
    </Button>
  );
}

function RouteFacts({ route, quickest }: { route: Route; quickest: Route }) {
  const { t } = useTranslation('safety');
  const extra = Math.round((route.durationSeconds - quickest.durationSeconds) / 60);
  const saved = quickest.areaDistanceMeters - route.areaDistanceMeters;
  return (
    <View style={styles.facts} testID="advice-facts">
      <Pill icon="timer-outline" label={extra >= 1 ? t('routes.facts.extra', { minutes: extra })
        : t('routes.facts.quickest')} />
      {saved >= 100 ? (
        <Pill tone="mint" icon="arrow-down" label={t('routes.facts.saved', { km: (saved / 1000).toFixed(1) })} />
      ) : null}
      {/* None passed is already said by the route's card. */}
      {route.hotspotsPassed > 0 ? <AreaPill count={route.hotspotsPassed} /> : null}
    </View>
  );
}

// Shown when another route than the suggested one is selected.
function Difference({ picked, suggested }: { picked: Route; suggested: Route }) {
  const { t } = useTranslation('safety');
  const parts = routeDifference(picked, suggested).map((part) => t(`routes.compare.${part.key}`, part.values ?? {}));
  return (
    <View style={styles.difference} testID="route-difference" accessibilityLiveRegion="polite">
      <Text variant="labelMedium" style={styles.navyText}>{t('routes.compare.title')}</Text>
      <Text variant="bodySmall" style={styles.differenceText}>{parts.join(' · ')}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: tokens.spacing.md },
  muted: { color: palette.muted },
  navyText: { color: palette.navy, fontWeight: '700' },
  flex: { flex: 1 },
  notice: {
    flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'flex-start', padding: tokens.spacing.md,
    borderRadius: tokens.radii.md, backgroundColor: palette.navySoft,
  },
  noticeText: { flex: 1, gap: tokens.spacing.xs },
  reasonRow: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  // A quiet white card with a mint edge, so the AI's words are set apart.
  facts: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs },
  retry: { alignSelf: 'flex-start' },
  // Marked out while another route is the one selected.
  elsewhere: {
    gap: tokens.spacing.xs, padding: tokens.spacing.sm, borderRadius: tokens.radii.md,
    backgroundColor: palette.navySoft,
  },
  difference: {
    gap: 2, paddingHorizontal: tokens.spacing.md, paddingVertical: tokens.spacing.sm,
    borderRadius: tokens.radii.md, backgroundColor: palette.navySoft,
  },
  differenceText: { color: palette.text },
  advice: {
    gap: tokens.spacing.sm, padding: tokens.spacing.md, borderRadius: tokens.radii.lg,
    backgroundColor: palette.surface, borderWidth: 1.5, borderColor: palette.mint,
  },
  adviceHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  adviceIcon: {
    width: 30, height: 30, borderRadius: 15, alignItems: 'center', justifyContent: 'center',
    backgroundColor: palette.mintLight,
  },
});
