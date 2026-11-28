import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button, Text } from 'react-native-paper';

import type { ExtraTime, PlaceSuggestion, TimePeriodFilter, TravelMode } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { displayFont, palette } from '../constants/palette';
import { RoadArt, type JourneyProgress } from './RoadArt';
import { ExtraTimeSelect } from './ExtraTimeSelect';
import { ModeToggle } from './ModeToggle';
import { TimeSelect } from './TimeSelect';
import { TripFields } from './TripFields';

export type PlannerTarget = 'origin' | 'destination';

export interface PlannerPoint {
  label: string;
  coordinate: { latitude: number; longitude: number };
}

interface JourneyPlannerProps {
  origin: PlannerPoint | null;
  destination: PlannerPoint | null;
  isLocating: boolean;
  // Why the current position could not be used, as a translation key.
  locationProblem?: 'planner.locationDenied' | 'planner.locationUnavailable' | null;
  isComparing: boolean;
  // How far along the journey the traveller is, shown on the road art.
  progress: JourneyProgress;
  travelMode: TravelMode;
  // The country's enabled modes, in its order. One mode needs no toggle.
  travelModes?: TravelMode[];
  onSelectTravelMode: (mode: TravelMode) => void;
  // The most extra time the traveller will give, asked with the journey.
  extraTime: ExtraTime;
  onSelectExtraTime: (extra: ExtraTime) => void;
  // The time of day the map and routes are for, and the one it is now.
  timePeriod: TimePeriodFilter;
  currentPeriod: TimePeriodFilter;
  onSelectTimePeriod: (period: TimePeriodFilter) => void;
  onSelectPlace: (target: PlannerTarget, place: PlaceSuggestion) => void;
  onClearPoint: (target: PlannerTarget) => void;
  onUseCurrentLocation: () => void;
  onSwap: () => void;
  onCompare: () => void;
}

export function JourneyPlanner({
  origin,
  destination,
  isLocating,
  locationProblem = null,
  isComparing,
  progress,
  travelMode,
  travelModes = ['walk', 'drive'],
  onSelectTravelMode,
  extraTime,
  onSelectExtraTime,
  timePeriod,
  currentPeriod,
  onSelectTimePeriod,
  onSelectPlace,
  onClearPoint,
  onUseCurrentLocation,
  onSwap,
  onCompare,
}: JourneyPlannerProps) {
  const { t } = useTranslation('safety');

  return (
    // The tab opens on the planner, straight on the screen: a serif headline,
    // then the winding road with the journey's steps.
    <View style={styles.hero} testID="planner-card">
      {/* The title and the road with its four steps read as one block. */}
      <View>
        <Text variant="headlineMedium" style={styles.title} accessibilityRole="header">{t('planner.title')}</Text>
        <RoadArt done={progress} style={styles.road} />
      </View>
      {/* Stays as it is once routes are compared, so anything can be changed.
          Walk or drive sits at the top right of the places it applies to. */}
      <View style={styles.places}>
        <View style={styles.askRow}>
          <Text variant="bodyMedium" style={styles.subtitle}>{t('planner.subtitle')}</Text>
          {travelModes.length > 1 ? (
            <ModeToggle value={travelMode} modes={travelModes} onChange={onSelectTravelMode} />
          ) : null}
        </View>
        <TripFields
          origin={origin}
          destination={destination}
          isLocating={isLocating}
          onSelectPlace={onSelectPlace}
          onClearPoint={onClearPoint}
          onUseCurrentLocation={onUseCurrentLocation}
          onSwap={onSwap}
        />
        <View style={styles.choices}>
          <TimeSelect value={timePeriod} current={currentPeriod} onChange={onSelectTimePeriod} />
          <ExtraTimeSelect value={extraTime} mode={travelMode} onChange={onSelectExtraTime} />
        </View>
      </View>

      {locationProblem ? (
        <Text variant="bodyMedium" style={styles.problem}>{t(locationProblem)}</Text>
      ) : null}

      <Button
        mode="contained"
        icon="directions"
        buttonColor={palette.navy}
        textColor={palette.onNavy}
        contentStyle={styles.compareContent}
        labelStyle={styles.compareLabel}
        loading={isComparing}
        disabled={!origin || !destination || isComparing}
        onPress={onCompare}
      >
        {t('planner.compare')}
      </Button>
    </View>
  );
}

const styles = StyleSheet.create({
  hero: { gap: tokens.spacing.md },
  title: { color: palette.navy, fontFamily: displayFont, fontWeight: '600', letterSpacing: -0.3 },
  places: { gap: tokens.spacing.sm },
  askRow: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  choices: { flexDirection: 'row', alignItems: 'flex-end', gap: tokens.spacing.sm },
  subtitle: { flex: 1, color: palette.muted },
  road: { marginHorizontal: -tokens.spacing.lg, width: 'auto', marginTop: -tokens.spacing.xs },
  problem: { color: palette.muted },
  compareContent: { height: 52 },
  compareLabel: { fontSize: 16, fontWeight: '700' },
});
