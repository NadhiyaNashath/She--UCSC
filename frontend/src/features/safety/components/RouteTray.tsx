import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import type { Route, RouteComparisonResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { routeIssues } from '../constants/issueTypes';
import { dockShadow, palette } from '../constants/palette';
import { usePickedRoute } from '../hooks/usePickedRoute';
import { AreaPill } from './AreaPill';
import { RouteCarousel } from './RouteCarousel';
import { Pill } from './SafetyUi';

interface RouteTrayProps {
  comparison: RouteComparisonResult;
  selectedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
  // The route being travelled, when shown during a journey.
  following?: { id: string; distanceMeters: number } | null;
}

function minutes(seconds: number) {
  return Math.max(1, Math.round(seconds / 60));
}

// The route options, fixed at the foot of the screen so they stay beside the map
// while the rest scrolls. During a journey they sit under the live card.
export function RouteTray({ comparison, selectedRouteId, onSelectRoute, following = null }: RouteTrayProps) {
  const { t } = useTranslation('safety');
  const { recommendedId, quickest, nothingToAvoid } = usePickedRoute(comparison);
  // Swiped through from the fastest to the slowest.
  const byTime = [...comparison.routes].sort((a, b) => a.durationSeconds - b.durationSeconds);

  return (
    // No visible heading: the route cards say what they are. Screen readers
    // still hear the section's name.
    <View style={[styles.tray, following && styles.attached]} testID="route-tray" accessibilityLabel={t('routes.title')}>
      <RouteCarousel ids={byTime.map((route) => route.id)} selectedId={selectedRouteId} onSelect={onSelectRoute}>
        {byTime.map((route) => (
          <RouteRow
            key={route.id}
            route={route}
            extraMeters={route.distanceMeters - quickest.distanceMeters}
            // How far it runs inside areas, said when there are routes to tell apart.
            showInside={comparison.routes.length > 1}
            muchLessInside={route.hotspotsPassed > 0
              && route.areaDistanceMeters < quickest.areaDistanceMeters * (2 / 3)}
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
            // Ids restart with each comparison, so the length is matched too.
            followed={route.id === following?.id && route.distanceMeters === following.distanceMeters}
            onPress={() => onSelectRoute(route.id)}
          />
        ))}
      </RouteCarousel>
    </View>
  );
}

interface RouteRowProps {
  route: Route;
  // How much further than the fastest route; negative when shorter.
  extraMeters: number;
  showInside: boolean;
  // At least a third less of it inside reported areas than the fastest route.
  muchLessInside: boolean;
  selected: boolean;
  recommended: boolean;
  lowestExposure: boolean;
  followed: boolean;
  onPress: () => void;
}

function RouteRow({
  route,
  extraMeters,
  showInside,
  muchLessInside,
  selected,
  recommended,
  lowestExposure,
  followed,
  onPress,
}: RouteRowProps) {
  const { t } = useTranslation('safety');
  // "Another route" would hide why a similar-looking one is offered.
  const label = t(route.role === 'alternative' && muchLessInside
    ? 'routes.lessNearReports' : `routes.role.${route.role}`);
  const issues = routeIssues(route);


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
            <Text variant="labelLarge" style={[styles.name, styles.flex]}>{label}</Text>
            {/* The number the written explanation calls this route. */}
            <Text variant="labelSmall" style={styles.muted}>
              {t('routes.number', { n: route.id.replace('route-', '') })}
            </Text>
            {selected ? <Icon source="check-circle" size={20} color={palette.mintDeep} /> : null}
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

          {/* The recommendation is stated in words, never by colour alone. */}
          <View style={styles.badges}>
            {followed ? <Pill tone="mint" icon="navigation-variant" label={t('journey.following')} /> : null}
            {recommended ? <Pill tone="mint" icon="shield-check" label={t('routes.recommended')} /> : null}
            {lowestExposure ? <Pill icon="chart-line-variant" label={t('routes.lowestExposure')} /> : null}
            <AreaPill count={route.hotspotsPassed} />
            {route.helpPoints.length > 0 ? (
              <Pill icon="police-badge" label={t('routes.policeNear', { count: route.helpPoints.length })} />
            ) : null}
            {showInside && route.areaDistanceMeters >= 100 ? (
              <Pill icon="map-marker-distance"
                label={t('routes.insideKm', { km: (route.areaDistanceMeters / 1000).toFixed(1) })} />
            ) : null}
          </View>

          {/* Every kind of report along the way, wrapping rather than cut off. */}
          {issues.length > 0 ? (
            <View style={styles.issues}>
              {issues.map((issue) => (
                <View key={issue.key} style={styles.issue}>
                  <Icon source={issue.icon} size={12} color={issue.color} />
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
  tray: {
    backgroundColor: palette.surface, borderTopLeftRadius: tokens.radii.lg, borderTopRightRadius: tokens.radii.lg,
    paddingHorizontal: tokens.spacing.lg, paddingTop: tokens.spacing.md, paddingBottom: tokens.spacing.sm,
    ...dockShadow,
  },
  // Under the live card, as one panel.
  attached: {
    borderTopLeftRadius: 0, borderTopRightRadius: 0, paddingTop: tokens.spacing.sm, shadowOpacity: 0, elevation: 0,
  },
  // Soft fills, no outlines. The chosen card turns mint and carries a tick.
  route: { flexGrow: 1, borderRadius: 18, backgroundColor: palette.navySoft, overflow: 'hidden' },
  routeSelected: { backgroundColor: palette.mintSoft },
  routeInner: { flexDirection: 'row' },
  routeContent: { flex: 1, gap: 2, paddingVertical: 6, paddingHorizontal: tokens.spacing.md },
  routeHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs },
  stats: { flexDirection: 'row', alignItems: 'baseline', gap: tokens.spacing.sm, flexWrap: 'wrap' },
  time: { color: palette.navy, fontWeight: '700' },
  name: { color: palette.navy, fontWeight: '700' },
  muted: { color: palette.muted },
  issues: { flexDirection: 'row', flexWrap: 'wrap', gap: 4, marginTop: 2 },
  issue: {
    flexDirection: 'row', alignItems: 'center', gap: 4, maxWidth: '100%', paddingHorizontal: 8, paddingVertical: 1,
    borderRadius: tokens.radii.pill, backgroundColor: palette.coralSoft,
  },
  issueText: { color: palette.text, flexShrink: 1 },
  flex: { flex: 1 },
});
