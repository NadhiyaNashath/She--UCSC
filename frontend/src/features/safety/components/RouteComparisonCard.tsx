import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { ActivityIndicator, Button, Icon, Text, TouchableRipple } from 'react-native-paper';

import type { ExtraTime, Route, RouteComparisonResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { routeIssues } from '../constants/issueTypes';
import { displayFont, palette } from '../constants/palette';
import { useRouteAdvice } from '../hooks/useRouteAdvice';
import { ChoiceRow } from './ChoiceRow';
import { RouteCarousel } from './RouteCarousel';
import { EvidenceMeter, InfoRow, Pill } from './SafetyUi';

interface RouteComparisonCardProps {
  comparison: RouteComparisonResult;
  selectedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
  // Called when the advice names the route it recommends.
  onRecommendation?: (routeId: string) => void;
  // Compares again with the new choice.
  onChangeExtraTime: (extra: ExtraTime) => void;
  isUpdating?: boolean;
}

function minutes(seconds: number) {
  return Math.max(1, Math.round(seconds / 60));
}

export function RouteComparisonCard({
  comparison,
  selectedRouteId,
  onSelectRoute,
  onRecommendation,
  onChangeExtraTime,
  isUpdating = false,
}: RouteComparisonCardProps) {
  const { t } = useTranslation('safety');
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
  const notice = nothingToAvoid ? 'nothingToAvoid'
    : comparison.clearRouteId === null ? 'noClearRoute' : 'noAlternative';
  const { extraTimeLimits: limits, hiddenRoute: hidden } = comparison;
  // Swiped through from the fastest to the slowest.
  const byTime = [...comparison.routes].sort((a, b) => a.durationSeconds - b.durationSeconds);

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

        {/* Nothing reported on these routes needs no box of its own: the line at
            the foot says what that does and does not mean. */}
        {/* A hidden route has its own line below, which says more. */}
        {recommendedId === null && comparison.hotspotDataAvailable && !nothingToAvoid && !hidden ? (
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

        {limits ? (
          <View style={styles.extra} testID="extra-time">
            <View style={styles.extraHeader}>
              <Text variant="labelMedium" style={styles.kicker}>{t('routes.extraChoice.title')}</Text>
              {isUpdating ? <ActivityIndicator size={14} color={palette.navy}
                accessibilityLabel={t('routes.extraChoice.updating')} /> : null}
            </View>
            <ChoiceRow<ExtraTime>
              value={comparison.extraTime}
              onChange={(value) => { if (value !== comparison.extraTime && !isUpdating) onChangeExtraTime(value); }}
              choices={[
                { value: 'default', label: t('routes.extraChoice.default', { minutes: limits.default }) },
                { value: 'more', label: t('routes.extraChoice.more', { minutes: limits.more }) },
                { value: 'any', label: t('routes.extraChoice.any') },
              ]}
            />
          </View>
        ) : null}

        {/* What the chosen extra time leaves out, with its real cost. */}
        {hidden ? (
          <View style={styles.hidden} testID="hidden-route">
            <Text variant="bodySmall" style={[styles.reasonText, styles.flex]}>
              {t('routes.extraChoice.hidden', { minutes: hidden.extraMinutes })}
            </Text>
            <Button mode="text" compact textColor={palette.navy} disabled={isUpdating}
              onPress={() => onChangeExtraTime(hidden.extraTime)}>
              {t('routes.extraChoice.show')}
            </Button>
          </View>
        ) : null}

        {/* Said where it matters: these lines are not real streets. */}
        {comparison.usesStreetNetwork ? null : (
          <InfoRow icon="vector-polyline" text={t('routes.approximateGeometry')} />
        )}

        <RouteCarousel ids={byTime.map((route) => route.id)} selectedId={selectedRouteId}
          onSelect={onSelectRoute}>
          {byTime.map((route) => (
            <RouteRow
              key={route.id}
              route={route}
              extraMeters={route.distanceMeters - quickest.distanceMeters}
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
              onPress={() => onSelectRoute(route.id)}
            />
          ))}
        </RouteCarousel>

        <RouteAdvicePanel
          initialStatus={comparison.advice.status}
          state={adviceState}
        />

    </View>
  );
}

// AI output is kept apart from the tool reasoning and stamped as an estimate.
// It arrives in the language on screen: Route Risk drafts in it and Integrity
// audits it there, falling back to a localised template.
function RouteAdvicePanel({ state, initialStatus }: {
  state: ReturnType<typeof useRouteAdvice>; initialStatus: 'pending' | 'unavailable';
}) {
  const { t } = useTranslation('safety');
  const { query, timedOut } = state;
  const advice = query.data;
  const unavailable = initialStatus === 'unavailable' || query.isError || timedOut || advice?.status === 'unavailable';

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
        <Text variant="bodyMedium" style={styles.muted}>{t('routes.advice.unavailable')}</Text>
      ) : advice?.status === 'ready' && advice.advice ? (
        <>
          <Text variant="bodyMedium" style={styles.adviceText}>{advice.advice}</Text>
          {/* How much the reports can say. That advice is checked is in "About the map". */}
          {advice.evidenceQuality ? (
            <EvidenceMeter level={advice.evidenceQuality}
              label={t(`routes.advice.evidence.${advice.evidenceQuality}`)} />
          ) : null}
          {/* Said plainly when no AI model chose or worded it. */}
          {advice.source !== 'route_risk_agent' || advice.pickedBy === 'rules' ? (
            <View style={styles.reasonRow}>
              <Icon source="file-document-outline" size={14} color={palette.mintDeep} />
              <Text variant="bodySmall" style={[styles.muted, styles.flex]}>
                {t(advice.source !== 'route_risk_agent' ? 'routes.advice.template' : 'routes.advice.rules')}
              </Text>
            </View>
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

interface RouteRowProps {
  route: Route;
  // How much further than the fastest route; negative when shorter.
  extraMeters: number;
  selected: boolean;
  recommended: boolean;
  lowestExposure: boolean;
  onPress: () => void;
}

function RouteRow({
  route,
  extraMeters,
  selected,
  recommended,
  lowestExposure,
  onPress,
}: RouteRowProps) {
  const { t } = useTranslation('safety');
  const label = t(`routes.role.${route.role}`);
  const issues = routeIssues(route);

  const passes = route.hotspotsPassed;
  // The heading already says it passes none.
  const saysClear = route.role === 'avoids-all' && passes === 0;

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
                ? ` · ${t('routes.extraTime', {
                  minutes: minutes(route.extraDurationSeconds),
                  km: `${extraMeters < 0 ? '−' : '+'}${(Math.abs(extraMeters) / 1000).toFixed(1)}`,
                })}`
                : ''}
            </Text>
          </View>

          {/* The recommendation is stated in words, never by colour alone. Each
              fact is said once: a card headed "avoids all reported areas" needs
              no pill repeating it. */}
          {recommended || lowestExposure || !saysClear ? (
            <View style={styles.badges}>
              {recommended ? <Pill tone="accent" icon="shield-check" label={t('routes.recommended')} /> : null}
              {lowestExposure ? <Pill icon="chart-line-variant" label={t('routes.lowestExposure')} /> : null}
              {saysClear ? null : (
                <Pill tone={passes > 0 ? 'coral' : 'mint'} icon={passes > 0 ? 'map-marker-alert' : 'map-marker-check'}
                  label={t('routes.hotspotsPassed', { count: passes })} />
              )}
            </View>
          ) : null}

          {/* The kinds of report, only for the route in focus and only when there are any. */}
          {selected && issues.length > 0 ? (
            <View style={styles.issues}>
              {issues.map((issue) => (
                <View key={issue.key} style={styles.issue}>
                  <Icon source={issue.icon} size={14} color={issue.color} />
                  <Text variant="labelSmall" style={styles.issueText}>{t(issue.labelKey)}</Text>
                </View>
              ))}
            </View>
          ) : null}
        </View>
      </View>
    </TouchableRipple>
  );
}

const styles = StyleSheet.create({
  section: { gap: tokens.spacing.md },
  extra: { gap: tokens.spacing.xs },
  extraHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  hidden: {
    flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm, paddingLeft: tokens.spacing.md,
    paddingRight: tokens.spacing.xs, paddingVertical: tokens.spacing.xs, borderRadius: tokens.radii.md,
    backgroundColor: palette.navySoft,
  },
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
  reasonRow: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  reasonText: { flex: 1, color: palette.text },
  kicker: { color: palette.muted, fontWeight: '700', letterSpacing: 0.8, textTransform: 'uppercase' },
  // A quiet white card with a mint edge, so the AI's words are set apart.
  advice: {
    gap: tokens.spacing.sm, padding: tokens.spacing.md, borderRadius: tokens.radii.lg,
    backgroundColor: palette.surface, borderWidth: 1.5, borderColor: palette.mint,
  },
  adviceHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  adviceIcon: {
    width: 30, height: 30, borderRadius: 15, alignItems: 'center', justifyContent: 'center',
    backgroundColor: palette.mintLight,
  },
  adviceText: { color: palette.text, lineHeight: 22 },
});
