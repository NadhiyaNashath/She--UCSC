import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button, Icon, IconButton, Text } from 'react-native-paper';

import type { PlaceSuggestion, TravelMode } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { displayFont, palette } from '../constants/palette';
import { ChoiceRow } from './ChoiceRow';
import { PlaceSearchField } from './PlaceSearchField';
import { RoadArt, Scribble, type JourneyProgress } from './RoadArt';
import { Disclosure } from './SafetyUi';

export type PlannerTarget = 'origin' | 'destination';

export const EXTRA_CHOICES = [5, 10, 20] as const;

const MODE_ICONS: Record<TravelMode, string> = { walk: 'walk', drive: 'car' };

export interface PlannerPoint {
  label: string;
  coordinate: { latitude: number; longitude: number };
}

interface JourneyPlannerProps {
  origin: PlannerPoint | null;
  destination: PlannerPoint | null;
  isLocating: boolean;
  isComparing: boolean;
  // How far along the journey the traveller is, shown on the road art.
  progress: JourneyProgress;
  travelMode: TravelMode;
  // The country's enabled modes, in its order. One mode needs no toggle.
  travelModes?: TravelMode[];
  onSelectTravelMode: (mode: TravelMode) => void;
  // The most extra minutes the traveller accepts for fewer reported areas;
  // null leaves it to the default allowance.
  maxExtraMinutes: number | null;
  onSelectMaxExtraMinutes: (minutes: number | null) => void;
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
  isComparing,
  progress,
  travelMode,
  travelModes = ['walk', 'drive'],
  onSelectTravelMode,
  maxExtraMinutes,
  onSelectMaxExtraMinutes,
  onSelectPlace,
  onClearPoint,
  onUseCurrentLocation,
  onSwap,
  onCompare,
}: JourneyPlannerProps) {
  const { t } = useTranslation('safety');
  // The extra-time allowance is a fine-tune; most trips never need it.
  const [showOptions, setShowOptions] = useState(maxExtraMinutes !== null);
  const [searchingStart, setSearchingStart] = useState(false);
  const [searchingEnd, setSearchingEnd] = useState(false);

  return (
    // The tab opens on the planner, straight on the screen: a serif headline
    // with the coral scribble, and the winding road beneath.
    <View style={styles.hero} testID="planner-card">
      <View style={styles.heading}>
        <Text variant="headlineMedium" style={styles.title} accessibilityRole="header">{t('planner.title')}</Text>
        <Scribble />
        <Text variant="bodyMedium" style={styles.subtitle}>{t('planner.subtitle')}</Text>
      </View>
      {/* From and To read as one trip, like the steps on the web landing page:
          a mint stop joined by a navy line to a coral destination. */}
      <View style={styles.points}>
        <View style={styles.point}>
          <View style={styles.rail}>
            <View style={[styles.stop, styles.stopStart]}><View style={styles.stopCore} /></View>
            <View style={styles.connector} />
          </View>
          <View style={styles.field}>
            <PlaceSearchField
              label={t('planner.start')}
              testID="planner-origin"
              value={origin?.label ?? ''}
              placeholder={t('planner.searchPlaceholder')}
              onSelect={(place) => onSelectPlace('origin', place)}
              onClear={() => onClearPoint('origin')}
              onSuggestionsChange={setSearchingStart}
            />
          </View>
        </View>
        <View style={styles.point}>
          {/* Floats where the two fields meet, so it takes no room of its own;
              hidden while a suggestion list is open there. */}
          {searchingStart || searchingEnd ? null : (
            <IconButton
              icon="swap-vertical"
              mode="contained"
              containerColor={palette.mint}
              iconColor={palette.navy}
              size={18}
              accessibilityLabel={t('planner.swap')}
              disabled={!origin && !destination}
              onPress={onSwap}
              style={styles.swap}
            />
          )}
          <View style={styles.rail}>
            <View style={[styles.stop, styles.stopEnd]}>
              <Icon source="map-marker" size={16} color={palette.navy} />
            </View>
          </View>
          <View style={styles.field}>
            <PlaceSearchField
              label={t('planner.end')}
              testID="planner-destination"
              value={destination?.label ?? ''}
              placeholder={t('planner.searchPlaceholder')}
              onSelect={(place) => onSelectPlace('destination', place)}
              onClear={() => onClearPoint('destination')}
              onSuggestionsChange={setSearchingEnd}
            />
          </View>
        </View>
      </View>

      <Button mode="text" icon="crosshairs-gps" textColor={palette.navy} loading={isLocating}
        onPress={onUseCurrentLocation} style={styles.locate}>
        {t('planner.useMyLocation')}
      </Button>

      {travelModes.length > 1 ? (
        <ChoiceRow
          value={travelMode}
          onChange={onSelectTravelMode}
          choices={travelModes.map((mode) => ({ value: mode, label: t(`planner.${mode}`), icon: MODE_ICONS[mode] }))}
        />
      ) : null}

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
      <Text variant="bodySmall" style={styles.hint}>{t('planner.hint')}</Text>
      <RoadArt done={progress} style={styles.road} />
    </View>
  );
}

const styles = StyleSheet.create({
  hero: { gap: tokens.spacing.md },
  heading: { gap: 2 },
  title: { color: palette.navy, fontFamily: displayFont, fontWeight: '600', letterSpacing: -0.3 },
  subtitle: { color: palette.muted, marginTop: tokens.spacing.xs },
  road: { marginHorizontal: -tokens.spacing.lg, width: 'auto' },
  points: { gap: tokens.spacing.sm },
  point: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  rail: { width: 30, alignItems: 'center', paddingTop: 12 },
  stop: {
    width: 30, height: 30, borderRadius: 15, alignItems: 'center', justifyContent: 'center',
    ...tokens.shadows.card,
  },
  stopStart: { backgroundColor: palette.mint },
  stopEnd: { backgroundColor: palette.coral },
  stopCore: { width: 8, height: 8, borderRadius: 4, backgroundColor: palette.navy },
  // The road between the two stops.
  connector: { width: 3, height: 34, marginTop: 2, marginBottom: -8, borderRadius: 2, backgroundColor: palette.mint },
  field: { flex: 1 },
  swap: {
    position: 'absolute', right: 48, top: -18, zIndex: 2, margin: 0, width: 34, height: 34,
    ...tokens.shadows.card,
  },
  locate: { alignSelf: 'flex-start', marginTop: -tokens.spacing.sm },
  compareContent: { height: 52 },
  compareLabel: { fontSize: 16, fontWeight: '700' },
  hint: { color: palette.muted, textAlign: 'center' },
});
