import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Keyboard, StyleSheet, View, type NativeScrollEvent, type NativeSyntheticEvent, type ScrollViewInstance } from 'react-native';
import { ActivityIndicator, Button, Icon, Text } from 'react-native-paper';

import type {
  AdviceLanguage,
  ExtraTime,
  Hotspot,
  HotspotsRequest,
  PlaceSuggestion,
  TimePeriodFilter,
  TravelMode,
} from '../../../services/contracts';
import { useCurrentLocation } from '../../../shared/hooks/useCurrentLocation';
import { ScreenContainer } from '../../../shared/layouts/ScreenContainer';
import { tokens } from '../../../shared/theme/tokens';
import { useContacts } from '../../account/hooks/useContacts';
import { FloatingTrip } from '../components/FloatingTrip';
import { HotspotDetailCard } from '../components/HotspotDetailCard';
import { JourneyPanel } from '../components/JourneyPanel';
import {
  JourneyPlanner,
  type PlannerPoint,
  type PlannerTarget,
} from '../components/JourneyPlanner';
import { AboutMapSheet } from '../components/AboutMapSheet';
import { EmptyAreasNotice } from '../components/MapEvidenceNotice';
import { RouteComparisonCard } from '../components/RouteComparisonCard';
import { SafetyMapCanvas } from '../components/SafetyMapCanvas';
import { StartJourneyButton } from '../components/StartJourneyButton';
import { TimePeriodSelector } from '../components/TimePeriodSelector';
import { useHotspots } from '../hooks/useHotspots';
import { useJourneyConfig } from '../hooks/useJourneyConfig';
import { useLiveJourney } from '../hooks/useLiveJourney';
import { palette } from '../constants/palette';
import { currentTimePeriod } from '../utils/currentTimePeriod';
import { defaultRouteId } from '../utils/defaultRoute';
import { useRouteComparison } from '../hooks/useRouteComparison';

// How long the time filter must rest before routes are compared again.
export const TIME_RECOMPARE_MS = 800;

function adviceLanguage(language: string): AdviceLanguage {
  return (['si', 'ta', 'en'] as const).find((code) => language.startsWith(code)) ?? 'en';
}

export function SafetyMapScreen() {
  const { t, i18n } = useTranslation('safety');
  // Defaults to the period you are actually travelling in; every other
  // period, and "any time", stay one tap away.
  const [timePeriod, setTimePeriod] = useState<TimePeriodFilter>(() => currentTimePeriod());
  const [origin, setOrigin] = useState<PlannerPoint | null>(null);
  const [destination, setDestination] = useState<PlannerPoint | null>(null);
  const [selectedHotspot, setSelectedHotspot] = useState<Hotspot | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [travelMode, setTravelMode] = useState<TravelMode>('walk');
  const [showAbout, setShowAbout] = useState(false);
  // Compared routes fold the inputs away until the traveller asks to change them.
  const [editingTrip, setEditingTrip] = useState(false);

  // The whole country, always: areas are clustered from every report in the
  // requested box, so a small or zoomed box would make areas shrink or vanish.
  const request = useMemo<HotspotsRequest>(() => ({ timePeriod }), [timePeriod]);
  const hotspotsQuery = useHotspots(request);
  const comparison = useRouteComparison();
  const location = useCurrentLocation();
  // The From and To fields sit in the top half of the planner: once that has
  // scrolled away, the two places float over the screen instead.
  const scrollRef = useRef<ScrollViewInstance>(null);
  const [plannerHeight, setPlannerHeight] = useState(0);
  const [pastPlanner, setPastPlanner] = useState(false);
  const compared = comparison.data;
  const summarised = compared !== undefined && !editingTrip && origin !== null && destination !== null;
  const handleScroll = useCallback((event: NativeSyntheticEvent<NativeScrollEvent>) => {
    // The compact card is short: float a copy only once it has nearly gone.
    const gone = summarised ? plannerHeight - 24 : plannerHeight * 0.55;
    setPastPlanner(plannerHeight > 0 && event.nativeEvent.contentOffset.y > gone);
  }, [plannerHeight, summarised]);
  const config = useJourneyConfig().data;
  const travelModes = useMemo<TravelMode[]>(
    () => (config && config.travelModes.length > 0 ? config.travelModes : ['walk', 'drive']), [config]);
  // A mode the country does not offer is never sent: its first mode stands in.
  const mode = travelModes.includes(travelMode) ? travelMode : travelModes[0];

  // A recomparison waiting on the time filter.
  const timeRecompare = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelTimeRecompare = useCallback(() => {
    if (timeRecompare.current) clearTimeout(timeRecompare.current);
    timeRecompare.current = null;
  }, []);
  useEffect(() => cancelTimeRecompare, [cancelTimeRecompare]);

  // Routes compared for places that have since changed are not shown. (A live
  // journey keeps the route it started with.)
  const { reset: resetComparison } = comparison;
  const dropComparison = useCallback(() => {
    cancelTimeRecompare();
    resetComparison();
    setSelectedRouteId(null);
  }, [cancelTimeRecompare, resetComparison]);

  const setPoint = useCallback((target: PlannerTarget, point: PlannerPoint) => {
    dropComparison();
    if (target === 'origin') setOrigin(point);
    else setDestination(point);
  }, [dropComparison]);

  const handleSelectPlace = useCallback(
    (target: PlannerTarget, place: PlaceSuggestion) => {
      setPoint(target, { label: place.name, coordinate: place.coordinate });
    },
    [setPoint],
  );

  const handleClearPoint = useCallback((target: PlannerTarget) => {
    if (target === 'origin') setOrigin(null);
    else setDestination(null);
    dropComparison();
  }, [dropComparison]);

  // Always the starting point: that is what a current position is for, and
  // there is no longer a selected field for it to land in.
  const handleUseCurrentLocation = useCallback(async () => {
    const coordinate = await location.request();
    if (!coordinate) return;
    setPoint('origin', { label: t('planner.myLocation'), coordinate });
  }, [location, setPoint, t]);

  // A route the traveller picked stays picked; otherwise the selection follows
  // the agent's recommendation when it arrives.
  const choseRoute = useRef(false);
  const chooseRoute = useCallback((routeId: string) => {
    choseRoute.current = true;
    setSelectedRouteId(routeId);
  }, []);
  const followRecommendation = useCallback((routeId: string) => {
    if (!choseRoute.current) setSelectedRouteId(routeId);
  }, []);

  const { compare } = comparison;
  // Every new comparison starts with the usual extra time; more is asked for
  // from the routes, once its real cost is known.
  const runComparison = useCallback((extraTime: ExtraTime, period: TimePeriodFilter, reuse: boolean) => {
    if (!origin || !destination) return;
    compare(
      {
        origin: origin.coordinate,
        destination: destination.coordinate,
        timePeriod: period,
        travelMode: mode,
        extraTime,
        // Route Risk drafts, and Integrity audits, in the language on screen.
        language: adviceLanguage(i18n.language),
      },
      {
        reuse,
        onShown: (result) => {
          choseRoute.current = false;
          setSelectedRouteId(defaultRouteId(result));
        },
      },
    );
  }, [compare, destination, i18n.language, mode, origin]);

  const handleCompare = useCallback(() => {
    // Out of the way, so the map and the routes can be seen.
    Keyboard.dismiss();
    cancelTimeRecompare();
    resetComparison();
    setEditingTrip(false);
    runComparison('default', timePeriod, false);
  }, [cancelTimeRecompare, resetComparison, runComparison, timePeriod]);

  // "Show it" and "Back to shorter routes": the routes stay until the new ones arrive.
  const handleChangeExtraTime = useCallback((extraTime: ExtraTime) => {
    runComparison(extraTime, timePeriod, true);
  }, [runComparison, timePeriod]);

  const handleSwap = useCallback(() => {
    setOrigin(destination);
    setDestination(origin);
    dropComparison();
  }, [destination, dropComparison, origin]);

  const currentPeriod = useMemo(() => currentTimePeriod(), []);
  const hotspots = hotspotsQuery.data?.hotspots ?? [];
  // The card follows the latest data: the area still at the tapped place, if
  // any, so its count never lags behind the one on the map.
  const openArea = selectedHotspot === null ? null : hotspots.find((area) =>
    Math.abs(area.center.latitude - selectedHotspot.center.latitude) < 0.005
    && Math.abs(area.center.longitude - selectedHotspot.center.longitude) < 0.005) ?? null;
  const routes = compared?.routes ?? [];
  const selectedRoute = routes.find((route) => route.id === selectedRouteId) ?? null;
  const journeyDestination = useMemo(
    () => (destination ? { label: destination.label, coordinate: destination.coordinate } : null),
    [destination],
  );
  const journey = useLiveJourney(selectedRoute, journeyDestination, compared?.travelMode ?? mode,
    hotspots);
  const contacts = useContacts();
  const primaryContact = contacts.data?.[0] ?? null;

  const windowDays = hotspotsQuery.data?.windowDays ?? 30;

  // Routes depend on the time of day too, so a new time compares them again. A
  // short wait first, so tapping along the choices asks only once. Not during a
  // journey, which keeps its route.
  const handleTimePeriod = (period: TimePeriodFilter) => {
    setTimePeriod(period);
    cancelTimeRecompare();
    if (period === timePeriod || journey.active || !(comparison.data || comparison.isPending)) return;
    timeRecompare.current = setTimeout(() => runComparison('default', period, true), TIME_RECOMPARE_MS);
  };

  return (
    <ScreenContainer
      scrollRef={scrollRef}
      onScroll={handleScroll}
      belowHeader
      // While travelling, the live card stays fixed at the foot of the screen.
      docked={journey.active || journey.interrupted ? (
        <JourneyPanel
          journey={journey}
          destinationLabel={journey.destinationLabel || destination?.label || ''}
          contact={primaryContact}
        />
      ) : null}
      floating={pastPlanner ? (
        <FloatingTrip origin={origin?.label ?? null} destination={destination?.label ?? null}
          onPress={() => {
            setEditingTrip(true);
            scrollRef.current?.scrollTo({ y: 0, animated: true });
          }} />
      ) : null}
    >
      <View onLayout={(event) => setPlannerHeight(event.nativeEvent.layout.height)} testID="planner-area">
      <JourneyPlanner
        origin={origin}
        destination={destination}
        travelMode={mode}
        travelModes={travelModes}
        onSelectTravelMode={setTravelMode}
        isLocating={location.status === 'loading'}
        locationProblem={location.status === 'denied' ? 'planner.locationDenied'
          : location.status === 'unavailable' ? 'planner.locationUnavailable' : null}
        isComparing={comparison.isPending}
        progress={{
          plan: origin !== null && destination !== null,
          // A comparison left over from places since cleared does not count.
          compare: origin !== null && destination !== null && comparison.data !== undefined,
          travel: journey.active,
          share: journey.share !== null,
        }}
        onSelectPlace={handleSelectPlace}
        onClearPoint={handleClearPoint}
        onUseCurrentLocation={handleUseCurrentLocation}
        onSwap={handleSwap}
        onCompare={handleCompare}
        summarised={summarised}
        onEdit={() => setEditingTrip(true)}
      />
      </View>

      <View style={styles.mapSection} testID="map-panel">
        {hotspotsQuery.isError ? (
          <View style={styles.errorBox}>
            <Icon source="cloud-alert" size={20} color={tokens.colors.status.error} />
            <Text variant="bodyMedium" style={styles.flex}>{t('map.loadFailed')}</Text>
          </View>
        ) : null}

        <View>
          <SafetyMapCanvas
            hotspots={hotspots}
            routes={routes}
            selectedRouteId={selectedRouteId}
            origin={origin?.coordinate ?? null}
            destination={destination?.coordinate ?? null}
            originLabel={origin?.label ?? t('planner.start')}
            destinationLabel={destination?.label ?? t('planner.end')}
            hotspotLabel={(hotspot) => t('map.reportCount', { count: hotspot.reportCount, days: windowDays })}
            routeLabel={(route) =>
              `${t(`routes.role.${route.role}`)} · ${t('routes.hotspotsPassed', { count: route.hotspotsPassed })}`
            }
            onHotspotPress={setSelectedHotspot}
            selectedHotspotId={openArea?.id ?? null}
            onRoutePress={chooseRoute}
            livePosition={journey.position}
            liveAccuracyMeters={journey.accuracyMeters}
            liveLabel={t('journey.youAreHere')}
            followedPath={journey.path}
            initialRegion={config?.initialRegion}
          />
          {/* Only invented areas are flagged on the map itself, so they are never taken for real ones. */}
          {hotspotsQuery.data?.dataSource === 'synthetic' ? (
            <View style={styles.mapBadges} pointerEvents="none">
              <View style={styles.mapBadge}>
                <Icon source="flask-outline" size={14} color={palette.navy} />
                <Text variant="labelMedium" style={styles.mapBadgeText}>{t('map.demoBadge')}</Text>
              </View>
            </View>
          ) : null}
          {/* Once routes are compared, the chosen one is started from the map's top corner. */}
          {compared && !journey.active ? (
            <StartJourneyButton
              journey={journey}
              canStart={selectedRoute !== null && destination !== null}
            />
          ) : null}
          {/* The tapped area's details sit at the foot of the map. */}
          {openArea ? (
            <View style={styles.areaCard} pointerEvents="box-none">
              <HotspotDetailCard hotspot={openArea} windowDays={windowDays}
                onClose={() => setSelectedHotspot(null)} />
            </View>
          ) : null}
          {hotspotsQuery.isPending ? (
            <View style={styles.mapLoading}>
              <ActivityIndicator color={palette.navy} accessibilityLabel={t('map.loading')} />
            </View>
          ) : null}
        </View>

        {/* How to read the map, until there are routes to read instead. */}
        {hotspots.length > 0 && !compared ? (
          <Text variant="bodySmall" style={styles.mapHint}>{t('planner.hint')}</Text>
        ) : null}
      </View>

      {/* The routes come straight after the map they are drawn on. */}
      {comparison.isError ? (
        <View style={styles.errorBox}>
          <Icon source="alert-circle-outline" size={20} color={tokens.colors.status.error} />
          <Text variant="bodyMedium" style={styles.flex}>{t('routes.loadFailed')}</Text>
        </View>
      ) : null}

      {compared ? (
        <RouteComparisonCard
          comparison={compared}
          onChangeExtraTime={handleChangeExtraTime}
          isUpdating={comparison.isPending}
          selectedRouteId={selectedRouteId}
          onSelectRoute={chooseRoute}
          onRecommendation={followRecommendation}
        />
      ) : null}

      {/* The time of day filters the map and the routes above. */}
      <View style={styles.mapSection} testID="time-filter">
        <TimePeriodSelector value={timePeriod} currentPeriod={currentPeriod} onChange={handleTimePeriod} />

        {hotspotsQuery.data && hotspots.length === 0 ? (
          <EmptyAreasNotice
            onShowAnyTime={timePeriod === 'all' ? undefined : () => handleTimePeriod('all')} />
        ) : null}
      </View>

      {/* What the map and routes can and cannot say, last of all. Raised,
          so it reads as something to press. */}
      {hotspotsQuery.data ? (
        <Button mode="elevated" icon="information-outline" buttonColor={palette.surface} textColor={palette.navy}
          style={styles.about} labelStyle={styles.aboutLabel} testID="about-map"
          onPress={() => setShowAbout(true)}>
          {t('map.aboutTitle')}
        </Button>
      ) : null}
      {hotspotsQuery.data ? (
        <AboutMapSheet visible={showAbout} onClose={() => setShowAbout(false)} result={hotspotsQuery.data}
          walkingFollowsRoads={compared !== undefined && compared.travelMode === 'walk'
            && compared.usesStreetNetwork && !compared.pedestrianProfileAvailable} />
      ) : null}
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  muted: { color: tokens.colors.textSecondary },
  flex: { flex: 1, color: tokens.colors.textPrimary },
  errorBox: {
    flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm, padding: tokens.spacing.md,
    borderRadius: tokens.radii.md, backgroundColor: tokens.colors.status.errorContainer,
  },
  mapBadges: {
    position: 'absolute', top: tokens.spacing.sm, left: tokens.spacing.sm, right: tokens.spacing.sm,
    flexDirection: 'row', flexWrap: 'wrap', gap: tokens.spacing.xs,
  },
  mapBadge: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 4,
    borderRadius: tokens.radii.pill, backgroundColor: palette.surface, ...tokens.shadows.card,
  },
  mapBadgeText: { color: palette.navy, fontWeight: '700' },
  mapSection: { gap: tokens.spacing.md },
  about: { alignSelf: 'center', borderRadius: tokens.radii.pill },
  aboutLabel: { fontWeight: '700' },
  mapHint: { color: tokens.colors.textSecondary, textAlign: 'center' },
  areaCard: { position: 'absolute', left: tokens.spacing.sm, right: tokens.spacing.sm, bottom: tokens.spacing.sm },
  mapLoading: {
    position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, alignItems: 'center', justifyContent: 'center',
    backgroundColor: 'rgba(254,252,247,0.6)', borderRadius: tokens.radii.md,
  },
});
