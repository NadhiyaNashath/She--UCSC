import { useCallback, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View, type NativeScrollEvent, type NativeSyntheticEvent, type ScrollViewInstance } from 'react-native';
import { ActivityIndicator, Icon, Text } from 'react-native-paper';

import type {
  AdviceLanguage,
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
import { EmptyAreasNotice, MapEvidenceNotice } from '../components/MapEvidenceNotice';
import { RouteComparisonCard } from '../components/RouteComparisonCard';
import { SafetyAreaList } from '../components/SafetyAreaList';
import { SafetyMapCanvas } from '../components/SafetyMapCanvas';
import { StartJourneyButton } from '../components/StartJourneyButton';
import { Disclosure } from '../components/SafetyUi';
import { TimePeriodSelector } from '../components/TimePeriodSelector';
import { useHotspots } from '../hooks/useHotspots';
import { useJourneyConfig } from '../hooks/useJourneyConfig';
import { useLiveJourney } from '../hooks/useLiveJourney';
import { palette } from '../constants/palette';
import { currentTimePeriod } from '../utils/currentTimePeriod';
import { useRouteComparison } from '../hooks/useRouteComparison';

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
  // EXTRA TIME LIMIT (removed for now):
  // const [maxExtraMinutes, setMaxExtraMinutes] = useState<number | null>(null);
  // Extra map detail stays folded: one open at a time keeps the tab short.
  const [mapDetail, setMapDetail] = useState<'list' | 'about' | null>(null);
  const toggleDetail = useCallback((detail: 'list' | 'about') =>
    setMapDetail((open) => (open === detail ? null : detail)), []);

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
  const mapTop = useRef(0);
  const [pastPlanner, setPastPlanner] = useState(false);
  const handleScroll = useCallback((event: NativeSyntheticEvent<NativeScrollEvent>) => {
    setPastPlanner(plannerHeight > 0 && event.nativeEvent.contentOffset.y > plannerHeight * 0.55);
  }, [plannerHeight]);
  const config = useJourneyConfig().data;
  const travelModes = useMemo<TravelMode[]>(
    () => (config && config.travelModes.length > 0 ? config.travelModes : ['walk', 'drive']), [config]);
  // A mode the country does not offer is never sent: its first mode stands in.
  const mode = travelModes.includes(travelMode) ? travelMode : travelModes[0];

  // Routes compared for places that have since changed are not shown. (A live
  // journey keeps the route it started with.)
  const { reset: resetComparison } = comparison;
  const dropComparison = useCallback(() => {
    resetComparison();
    setSelectedRouteId(null);
  }, [resetComparison]);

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

  const handleCompare = useCallback(() => {
    if (!origin || !destination) return;
    comparison.mutate(
      {
        origin: origin.coordinate,
        destination: destination.coordinate,
        timePeriod,
        travelMode: mode,
        // Route Risk drafts, and Integrity audits, in the language on screen.
        language: adviceLanguage(i18n.language),
        // EXTRA TIME LIMIT (removed for now):
        // ...(maxExtraMinutes === null ? {} : { maxExtraMinutes }),
      },
      { onSuccess: (result) => setSelectedRouteId(result.recommendedRouteId ?? result.routes[0].id) },
    );
  }, [comparison, destination, i18n.language, mode, origin, timePeriod]);

  const handleSwap = useCallback(() => {
    setOrigin(destination);
    setDestination(origin);
    dropComparison();
  }, [destination, dropComparison, origin]);

  const currentPeriod = useMemo(() => currentTimePeriod(), []);
  const hotspots = hotspotsQuery.data?.hotspots ?? [];
  const routes = comparison.data?.routes ?? [];
  const selectedRoute = routes.find((route) => route.id === selectedRouteId) ?? null;
  const journeyDestination = useMemo(
    () => (destination ? { label: destination.label, coordinate: destination.coordinate } : null),
    [destination],
  );
  const journey = useLiveJourney(selectedRoute, journeyDestination, comparison.data?.travelMode ?? mode,
    hotspots);
  const contacts = useContacts();
  const primaryContact = contacts.data?.[0] ?? null;

  const windowDays = hotspotsQuery.data?.windowDays ?? 30;

  return (
    <ScreenContainer
      scrollRef={scrollRef}
      onScroll={handleScroll}
      belowHeader
      // While travelling, the live card stays fixed at the foot of the screen.
      docked={journey.active ? (
        <JourneyPanel
          journey={journey}
          destinationLabel={journey.destinationLabel || destination?.label || ''}
          contact={primaryContact}
        />
      ) : null}
      floating={pastPlanner ? (
        <FloatingTrip origin={origin?.label ?? null} destination={destination?.label ?? null}
          onPress={() => scrollRef.current?.scrollTo({ y: 0, animated: true })} />
      ) : null}
    >
      <View onLayout={(event) => setPlannerHeight(event.nativeEvent.layout.height)} testID="planner-area">
      <JourneyPlanner
        origin={origin}
        destination={destination}
        travelMode={mode}
        travelModes={travelModes}
        onSelectTravelMode={setTravelMode}
        // EXTRA TIME LIMIT (removed for now):
        // maxExtraMinutes={maxExtraMinutes}
        // onSelectMaxExtraMinutes={setMaxExtraMinutes}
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
      />
      </View>

      <View style={styles.mapSection} testID="map-panel"
        onLayout={(event) => { mapTop.current = event.nativeEvent.layout.y; }}>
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
            onRoutePress={setSelectedRouteId}
            livePosition={journey.position}
            liveAccuracyMeters={journey.accuracyMeters}
            liveLabel={t('journey.youAreHere')}
            initialRegion={config?.initialRegion}
          />
          {/* Floating on the map, like the web map's pills: how many areas, and whether they are demo data. */}
          {hotspotsQuery.data ? (
            <View style={styles.mapBadges} pointerEvents="none">
              <View style={styles.mapBadge}>
                <View style={styles.areaDot} />
                <Text variant="labelMedium" style={styles.mapBadgeText}>
                  {t('map.areaCount', { count: hotspots.length })}
                </Text>
              </View>
              {hotspotsQuery.data.dataSource === 'synthetic' ? (
                <View style={styles.mapBadge}>
                  <Icon source="flask-outline" size={14} color={palette.navy} />
                  <Text variant="labelMedium" style={styles.mapBadgeText}>{t('map.demoBadge')}</Text>
                </View>
              ) : null}
            </View>
          ) : null}
          {/* Once routes are compared, the chosen one is started from the map's corner. */}
          {comparison.data && !journey.active ? (
            <StartJourneyButton
              journey={journey}
              canStart={selectedRoute !== null && destination !== null}
            />
          ) : null}
          {/* The tapped area's details sit on the map, above the start button when there is one. */}
          {selectedHotspot ? (
            <View style={[styles.areaCard, comparison.data && !journey.active ? styles.areaCardAboveStart : null]}
              pointerEvents="box-none">
              <HotspotDetailCard hotspot={selectedHotspot} windowDays={windowDays}
                onClose={() => setSelectedHotspot(null)} />
            </View>
          ) : null}
          {hotspotsQuery.isPending ? (
            <View style={styles.mapLoading}>
              <ActivityIndicator color={palette.navy} accessibilityLabel={t('map.loading')} />
            </View>
          ) : null}
        </View>

        {/* Beside the map it is about, and only when there is an area to tap. */}
        {/* Under the map it filters. */}
        <TimePeriodSelector value={timePeriod} currentPeriod={currentPeriod} onChange={setTimePeriod} />

        {/* Said in the open, not only under "About": a gap on the map is not a clean bill. */}
        {hotspots.length > 0 ? (
          <View style={styles.mapNotes}>
            <Text variant="bodySmall" style={styles.mapCaveat}>{t('map.blankNote')}</Text>
            <Text variant="bodySmall" style={styles.mapHint}>{t('planner.hint')}</Text>
          </View>
        ) : null}

        {hotspotsQuery.data && hotspots.length === 0 ? (
          <EmptyAreasNotice
            onShowAnyTime={timePeriod === 'all' ? undefined : () => setTimePeriod('all')} />
        ) : null}

        {hotspots.length > 0 ? (
          <Disclosure label={t('map.listTitle')} icon="map-marker-alert" count={hotspots.length} tone="coral"
            open={mapDetail === 'list'} onToggle={() => toggleDetail('list')}>
            <SafetyAreaList
              hotspots={hotspots}
              windowDays={windowDays}
              selectedId={selectedHotspot?.id ?? null}
              // Chosen from the list below: bring the map, and its card, into view.
              onSelect={(hotspot) => {
                setSelectedHotspot(hotspot);
                scrollRef.current?.scrollTo({ y: mapTop.current, animated: true });
              }}
            />
          </Disclosure>
        ) : null}
      </View>



      {comparison.isError ? (
        <View style={styles.errorBox}>
          <Icon source="alert-circle-outline" size={20} color={tokens.colors.status.error} />
          <Text variant="bodyMedium" style={styles.flex}>{t('routes.loadFailed')}</Text>
        </View>
      ) : null}

      {comparison.data ? (
        <RouteComparisonCard
          comparison={comparison.data}
          // The map already says there is nothing reported; do not say it twice.
          mapHasNoAreas={hotspotsQuery.data !== undefined && hotspots.length === 0}
          selectedRouteId={selectedRouteId}
          onSelectRoute={setSelectedRouteId}
        />
      ) : null}

      {/* What the map's areas mean and their limits, last of all. */}
      {hotspotsQuery.data ? (
        <Disclosure label={t('map.aboutTitle')} icon="information-outline" tone="mint"
          open={mapDetail === 'about'} onToggle={() => toggleDetail('about')}>
          <MapEvidenceNotice result={hotspotsQuery.data} />
        </Disclosure>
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
  areaDot: { width: 10, height: 10, borderRadius: 5, backgroundColor: palette.coral },
  mapSection: { gap: tokens.spacing.md },
  mapNotes: { gap: tokens.spacing.xs },
  mapCaveat: { color: tokens.colors.textPrimary, textAlign: 'center', fontWeight: '700' },
  mapHint: { color: tokens.colors.textSecondary, textAlign: 'center' },
  areaCard: { position: 'absolute', left: tokens.spacing.sm, right: tokens.spacing.sm, bottom: tokens.spacing.sm },
  areaCardAboveStart: { bottom: 64 },
  mapLoading: {
    position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, alignItems: 'center', justifyContent: 'center',
    backgroundColor: 'rgba(254,252,247,0.6)', borderRadius: tokens.radii.md,
  },
});
