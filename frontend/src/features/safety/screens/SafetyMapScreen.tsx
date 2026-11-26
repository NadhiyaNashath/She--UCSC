import { useCallback, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { ActivityIndicator, Icon, Text } from 'react-native-paper';

import type {
  AdviceLanguage,
  Hotspot,
  HotspotsRequest,
  PlaceSuggestion,
  TimePeriodFilter,
  TravelMode,
} from '../../../services/contracts';
import { LanguageSwitcher } from '../../../shared/components/LanguageSwitcher';
import { SectionCard } from '../../../shared/components/SectionCard';
import { useCurrentLocation } from '../../../shared/hooks/useCurrentLocation';
import { ScreenContainer } from '../../../shared/layouts/ScreenContainer';
import { tokens } from '../../../shared/theme/tokens';
import { useContacts } from '../../account/hooks/useContacts';
import { HotspotDetailCard } from '../components/HotspotDetailCard';
import { JourneyPanel } from '../components/JourneyPanel';
import {
  JourneyPlanner,
  type PlannerPoint,
  type PlannerTarget,
} from '../components/JourneyPlanner';
import { MapEvidenceNotice } from '../components/MapEvidenceNotice';
import { MapLegend } from '../components/MapLegend';
import { RouteComparisonCard } from '../components/RouteComparisonCard';
import { SafetyAreaList } from '../components/SafetyAreaList';
import { SafetyMapCanvas } from '../components/SafetyMapCanvas';
import { SafetyMapHeader } from '../components/SafetyMapHeader';
import { Panel } from '../components/SafetyUi';
import { TimePeriodSelector } from '../components/TimePeriodSelector';
import { useHotspots } from '../hooks/useHotspots';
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
  const [maxExtraMinutes, setMaxExtraMinutes] = useState<number | null>(null);

  // The whole country, always: areas are clustered from every report in the
  // requested box, so a small or zoomed box would make areas shrink or vanish.
  const request = useMemo<HotspotsRequest>(() => ({ timePeriod }), [timePeriod]);
  const hotspotsQuery = useHotspots(request);
  const comparison = useRouteComparison();
  const location = useCurrentLocation();

  const setPoint = useCallback((target: PlannerTarget, point: PlannerPoint) => {
    if (target === 'origin') setOrigin(point);
    else setDestination(point);
  }, []);

  const handleSelectPlace = useCallback(
    (target: PlannerTarget, place: PlaceSuggestion) => {
      setPoint(target, { label: place.name, coordinate: place.coordinate });
    },
    [setPoint],
  );

  const handleClearPoint = useCallback((target: PlannerTarget) => {
    if (target === 'origin') setOrigin(null);
    else setDestination(null);
    setSelectedRouteId(null);
  }, []);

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
        travelMode,
        // Route Risk drafts, and Integrity audits, in the language on screen.
        language: adviceLanguage(i18n.language),
        ...(maxExtraMinutes === null ? {} : { maxExtraMinutes }),
      },
      { onSuccess: (result) => setSelectedRouteId(result.recommendedRouteId ?? result.routes[0].id) },
    );
  }, [comparison, destination, i18n.language, maxExtraMinutes, origin, timePeriod, travelMode]);

  const handleSwap = useCallback(() => {
    setOrigin(destination);
    setDestination(origin);
  }, [destination, origin]);

  const currentPeriod = useMemo(() => currentTimePeriod(), []);
  const hotspots = hotspotsQuery.data?.hotspots ?? [];
  const routes = comparison.data?.routes ?? [];
  const selectedRoute = routes.find((route) => route.id === selectedRouteId) ?? null;
  const journeyDestination = useMemo(
    () => (destination ? { label: destination.label, coordinate: destination.coordinate } : null),
    [destination],
  );
  const journey = useLiveJourney(selectedRoute, journeyDestination, comparison.data?.travelMode ?? travelMode,
    hotspots);
  const contacts = useContacts();
  const primaryContact = contacts.data?.[0] ?? null;

  const windowDays = hotspotsQuery.data?.windowDays ?? 30;
  const journeyPanel = comparison.data || journey.active ? (
    <JourneyPanel
      journey={journey}
      canStart={selectedRoute !== null && destination !== null}
      destinationLabel={journey.destinationLabel || destination?.label || ''}
      contact={primaryContact}
    />
  ) : null;

  return (
    <ScreenContainer>
      <SafetyMapHeader
        areaCount={hotspotsQuery.data ? hotspots.length : null}
        synthetic={hotspotsQuery.data?.dataSource === 'synthetic'}
      />

      {/* While travelling, the live card leads: it is what matters right now. */}
      {journey.active ? journeyPanel : null}

      <Panel title={t('map.sectionTitle')} subtitle={t('map.title')} icon="map-outline" iconTone="coral"
        testID="map-panel">
        <TimePeriodSelector value={timePeriod} currentPeriod={currentPeriod} onChange={setTimePeriod} />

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
          />
          {hotspotsQuery.isPending ? (
            <View style={styles.mapLoading}>
              <ActivityIndicator color={palette.navy} accessibilityLabel={t('map.loading')} />
            </View>
          ) : null}
        </View>

        <MapLegend showRoutes={routes.length > 0} showLive={journey.position !== null} />

        {hotspotsQuery.data?.dataSource === 'synthetic' ? (
          <View style={styles.demo}>
            <Icon source="flask-outline" size={18} color={palette.coralDeep} />
            <Text variant="bodySmall" style={styles.flex}>{t('map.syntheticData')}</Text>
          </View>
        ) : null}
      </Panel>

      {selectedHotspot ? (
        <HotspotDetailCard hotspot={selectedHotspot} windowDays={windowDays}
          onClose={() => setSelectedHotspot(null)} />
      ) : null}

      <JourneyPlanner
        origin={origin}
        destination={destination}
        travelMode={travelMode}
        onSelectTravelMode={setTravelMode}
        maxExtraMinutes={maxExtraMinutes}
        onSelectMaxExtraMinutes={setMaxExtraMinutes}
        isLocating={location.status === 'loading'}
        isComparing={comparison.isPending}
        onSelectPlace={handleSelectPlace}
        onClearPoint={handleClearPoint}
        onUseCurrentLocation={handleUseCurrentLocation}
        onSwap={handleSwap}
        onCompare={handleCompare}
      />

      {location.status === 'denied' ? (
        <Text variant="bodyMedium" style={styles.muted}>{t('planner.locationDenied')}</Text>
      ) : null}
      {location.status === 'unavailable' ? (
        <Text variant="bodyMedium" style={styles.muted}>{t('planner.locationUnavailable')}</Text>
      ) : null}

      {comparison.isError ? (
        <View style={styles.errorBox}>
          <Icon source="alert-circle-outline" size={20} color={tokens.colors.status.error} />
          <Text variant="bodyMedium" style={styles.flex}>{t('routes.loadFailed')}</Text>
        </View>
      ) : null}

      {comparison.data ? (
        <RouteComparisonCard
          comparison={comparison.data}
          selectedRouteId={selectedRouteId}
          onSelectRoute={setSelectedRouteId}
        />
      ) : null}

      {journey.active ? null : journeyPanel}

      {/* Background, folded: what the areas mean, every area as text, and the limits. */}
      <View style={styles.aboutHeader}>
        <Icon source="information-outline" size={20} color={palette.navy} />
        <Text variant="titleMedium" style={styles.aboutTitle} accessibilityRole="header">{t('map.aboutTitle')}</Text>
      </View>

      {hotspotsQuery.data ? <MapEvidenceNotice result={hotspotsQuery.data} /> : null}

      <SafetyAreaList
        hotspots={hotspots}
        windowDays={windowDays}
        selectedId={selectedHotspot?.id ?? null}
        onSelect={setSelectedHotspot}
      />

      <SectionCard title={t('estimateTitle')} icon="shield-alert-outline" defaultOpen={false}>
        <Text variant="bodyLarge">{t('estimateDescription')}</Text>
      </SectionCard>

      <LanguageSwitcher />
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
  mapLoading: {
    position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, alignItems: 'center', justifyContent: 'center',
    backgroundColor: 'rgba(254,252,247,0.6)', borderRadius: tokens.radii.md,
  },
  demo: {
    flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm, padding: tokens.spacing.sm,
    borderRadius: tokens.radii.sm, backgroundColor: palette.coralSoft,
  },
  aboutHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm, marginTop: tokens.spacing.sm },
  aboutTitle: { color: palette.navy, fontWeight: '700' },
});
