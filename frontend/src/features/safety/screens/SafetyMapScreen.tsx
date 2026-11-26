import { useCallback, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { ActivityIndicator, Card, Icon, Text } from 'react-native-paper';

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
import { RouteComparisonCard } from '../components/RouteComparisonCard';
import { SafetyAreaList } from '../components/SafetyAreaList';
import { SafetyMapCanvas } from '../components/SafetyMapCanvas';
import { TimePeriodSelector } from '../components/TimePeriodSelector';
import { useHotspots } from '../hooks/useHotspots';
import { useLiveJourney } from '../hooks/useLiveJourney';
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

  return (
    <ScreenContainer>
      <View style={styles.brand}>
        <Icon source="map-marker-radius-outline" size={32} color={tokens.colors.primary} />
        <View style={styles.brandText}>
          <Text variant="titleLarge" style={styles.heading} accessibilityRole="header">
            {t('title')}
          </Text>
          <Text variant="bodyMedium" style={styles.muted}>{t('map.title')}</Text>
        </View>
      </View>
      <LanguageSwitcher />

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

      <SafetyMapCanvas
        hotspots={hotspots}
        routes={routes}
        selectedRouteId={selectedRouteId}
        origin={origin?.coordinate ?? null}
        destination={destination?.coordinate ?? null}
        originLabel={origin?.label ?? t('planner.start')}
        destinationLabel={destination?.label ?? t('planner.end')}
        hotspotLabel={(hotspot) =>
          t('map.reportCount', {
            count: hotspot.reportCount,
            days: hotspotsQuery.data?.windowDays ?? 30,
          })
        }
        routeLabel={(route) =>
          `${t(`routes.role.${route.role}`)} · ${t('routes.hotspotsPassed', {
            count: route.hotspotsPassed,
          })}`
        }
        onHotspotPress={setSelectedHotspot}
        onRoutePress={setSelectedRouteId}
        livePosition={journey.position}
        liveAccuracyMeters={journey.accuracyMeters}
        liveLabel={t('journey.youAreHere')}
      />

      {hotspotsQuery.data?.dataSource === 'synthetic' ? (
        <Text variant="bodySmall" style={styles.demo}>{t('map.syntheticData')}</Text>
      ) : null}

      {comparison.isError ? (
        <Card mode="outlined" style={styles.errorCard}>
          <Card.Content>
            <Text variant="bodyLarge">{t('routes.loadFailed')}</Text>
          </Card.Content>
        </Card>
      ) : null}

      {comparison.data ? (
        <RouteComparisonCard
          comparison={comparison.data}
          selectedRouteId={selectedRouteId}
          onSelectRoute={setSelectedRouteId}
        />
      ) : null}

      {comparison.data || journey.active ? (
        <JourneyPanel
          journey={journey}
          canStart={selectedRoute !== null && destination !== null}
          destinationLabel={journey.destinationLabel || destination?.label || ''}
          contact={primaryContact}
        />
      ) : null}

      {selectedHotspot ? (
        <HotspotDetailCard
          hotspot={selectedHotspot}
          windowDays={hotspotsQuery.data?.windowDays ?? 30}
        />
      ) : null}

      <SafetyAreaList
        hotspots={hotspots}
        windowDays={hotspotsQuery.data?.windowDays ?? 30}
        selectedId={selectedHotspot?.id ?? null}
        onSelect={setSelectedHotspot}
      />

      <TimePeriodSelector
        value={timePeriod}
        currentPeriod={currentPeriod}
        onChange={setTimePeriod}
      />

      {hotspotsQuery.isPending ? (
        <ActivityIndicator accessibilityLabel={t('map.loading')} />
      ) : null}

      {hotspotsQuery.isError ? (
        <Card mode="outlined" style={styles.errorCard}>
          <Card.Content>
            <Text variant="bodyLarge">{t('map.loadFailed')}</Text>
          </Card.Content>
        </Card>
      ) : null}

      {hotspotsQuery.data ? <MapEvidenceNotice result={hotspotsQuery.data} /> : null}

      {/* Folded by default; the heading carries the caveat on its own. The
          route card states its own limits where a route is actually chosen. */}
      <SectionCard title={t('estimateTitle')} icon="shield-alert-outline" defaultOpen={false}>
        <Text variant="bodyLarge">{t('estimateDescription')}</Text>
      </SectionCard>
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  brand: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.md },
  brandText: { flex: 1, gap: tokens.spacing.xs },
  heading: { color: tokens.colors.primaryDark },
  muted: { color: tokens.colors.textSecondary },
  card: { borderColor: tokens.colors.border, borderRadius: tokens.radii.lg, ...tokens.shadows.card },
  errorCard: { borderColor: tokens.colors.status.error },
  demo: { color: tokens.colors.coralDeep },
});
