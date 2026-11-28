// EXTRA TIME LIMIT (removed for now): import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button, Text } from 'react-native-paper';

import type { PlaceSuggestion, TravelMode } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { displayFont, palette } from '../constants/palette';
// EXTRA TIME LIMIT (removed for now): import { ChoiceRow } from './ChoiceRow';
import { RoadArt, type JourneyProgress } from './RoadArt';
// EXTRA TIME LIMIT (removed for now): import { Disclosure } from './SafetyUi';
import { ModeToggle } from './ModeToggle';
import { TripFields } from './TripFields';

export type PlannerTarget = 'origin' | 'destination';

// EXTRA TIME LIMIT (removed for now):
// export const EXTRA_CHOICES = [5, 10, 20] as const;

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
  // EXTRA TIME LIMIT (removed for now):
  // // The most extra minutes the traveller accepts for fewer reported areas;
  // // null leaves it to the default allowance.
  // maxExtraMinutes: number | null;
  // onSelectMaxExtraMinutes: (minutes: number | null) => void;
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
  // EXTRA TIME LIMIT (removed for now):
  // maxExtraMinutes,
  // onSelectMaxExtraMinutes,
  onSelectPlace,
  onClearPoint,
  onUseCurrentLocation,
  onSwap,
  onCompare,
}: JourneyPlannerProps) {
  const { t } = useTranslation('safety');
  // EXTRA TIME LIMIT (removed for now):
  // // The extra-time allowance is a fine-tune; most trips never need it.
  // const [showOptions, setShowOptions] = useState(maxExtraMinutes !== null);

  return (
    // The tab opens on the planner, straight on the screen: a serif headline,
    // then the winding road with the journey's steps.
    <View style={styles.hero} testID="planner-card">
      {/* The title and the road with its four steps read as one block. */}
      <View>
        <Text variant="headlineMedium" style={styles.title} accessibilityRole="header">{t('planner.title')}</Text>
        <RoadArt done={progress} style={styles.road} />
      </View>
      {/* Walk or drive sits at the top right of the places it applies to. */}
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
      </View>

      {locationProblem ? (
        <Text variant="bodyMedium" style={styles.problem}>{t(locationProblem)}</Text>
      ) : null}

      {/* EXTRA TIME LIMIT (removed for now):
      <Disclosure
        label={maxExtraMinutes === null ? t('planner.extraTitle')
          : `${t('planner.extraTitle')} · ${t('planner.extraMinutes', { minutes: maxExtraMinutes })}`}
        icon="timer-plus-outline"
        open={showOptions}
        onToggle={() => setShowOptions((open) => !open)}
      >
        <ChoiceRow
          value={maxExtraMinutes === null ? 'auto' : String(maxExtraMinutes)}
          onChange={(value) => onSelectMaxExtraMinutes(value === 'auto' ? null : Number(value))}
          choices={[
            { value: 'auto', label: t('planner.extraAuto'), accessibilityLabel: t('planner.extraAutoLabel') },
            ...EXTRA_CHOICES.map((minutes) => ({
              value: String(minutes),
              label: t('planner.extraMinutes', { minutes }),
              accessibilityLabel: t('planner.extraMinutesLabel', { minutes }),
            })),
          ]}
        />
      </Disclosure>
      */}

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
  subtitle: { flex: 1, color: palette.muted },
  road: { marginHorizontal: -tokens.spacing.lg, width: 'auto', marginTop: -tokens.spacing.xs },
  problem: { color: palette.muted },
  compareContent: { height: 52 },
  compareLabel: { fontSize: 16, fontWeight: '700' },
});
