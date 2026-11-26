import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button, Icon, IconButton, SegmentedButtons, Text } from 'react-native-paper';

import type { PlaceSuggestion, TravelMode } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { PlaceSearchField } from './PlaceSearchField';
import { Panel } from './SafetyUi';

export type PlannerTarget = 'origin' | 'destination';

export const EXTRA_CHOICES = [5, 10, 20] as const;

export interface PlannerPoint {
  label: string;
  coordinate: { latitude: number; longitude: number };
}

interface JourneyPlannerProps {
  origin: PlannerPoint | null;
  destination: PlannerPoint | null;
  isLocating: boolean;
  isComparing: boolean;
  travelMode: TravelMode;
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
  travelMode,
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

  return (
    <Panel title={t('planner.title')} subtitle={t('planner.subtitle')} icon="map-marker-path" testID="planner-card">
      {/* From and To read as one trip: a navy start dot joined to a coral pin. */}
      <View style={styles.trip}>
        <View style={styles.points}>
          <View style={styles.point}>
            <View style={styles.rail}>
              <View style={styles.startDot} />
              <View style={styles.connector} />
            </View>
            <View style={styles.field}>
              <PlaceSearchField
                label={t('planner.start')}
                icon="record-circle-outline"
                testID="planner-origin"
                value={origin?.label ?? ''}
                placeholder={t('planner.searchPlaceholder')}
                onSelect={(place) => onSelectPlace('origin', place)}
                onClear={() => onClearPoint('origin')}
              />
            </View>
          </View>
          <View style={styles.point}>
            <View style={styles.rail}>
              <Icon source="map-marker" size={22} color={palette.coralDeep} />
            </View>
            <View style={styles.field}>
              <PlaceSearchField
                label={t('planner.end')}
                icon="map-marker-check-outline"
                testID="planner-destination"
                value={destination?.label ?? ''}
                placeholder={t('planner.searchPlaceholder')}
                onSelect={(place) => onSelectPlace('destination', place)}
                onClear={() => onClearPoint('destination')}
              />
            </View>
          </View>
        </View>
        <IconButton
          icon="swap-vertical"
          mode="contained-tonal"
          containerColor={palette.navySoft}
          iconColor={palette.navy}
          size={20}
          accessibilityLabel={t('planner.swap')}
          disabled={!origin && !destination}
          onPress={onSwap}
          style={styles.swap}
        />
      </View>

      <Button mode="text" icon="crosshairs-gps" textColor={palette.navy} loading={isLocating}
        onPress={onUseCurrentLocation} style={styles.locate}>
        {t('planner.useMyLocation')}
      </Button>

      <View style={styles.option}>
        <SegmentedButtons
          value={travelMode}
          onValueChange={(mode) => onSelectTravelMode(mode as TravelMode)}
          theme={segmentTheme}
          buttons={[
            { value: 'walk', label: t('planner.walk'), icon: 'walk', style: styles.segment },
            { value: 'drive', label: t('planner.drive'), icon: 'car', style: styles.segment },
          ]}
        />
      </View>

      <View style={styles.option}>
        <View style={styles.optionTitle}>
          <Icon source="timer-plus-outline" size={18} color={palette.navy} />
          <Text variant="labelLarge" style={styles.optionLabel} nativeID="planner-extra-label">
            {t('planner.extraTitle')}
          </Text>
        </View>
        <SegmentedButtons
          value={maxExtraMinutes === null ? 'auto' : String(maxExtraMinutes)}
          onValueChange={(value) => onSelectMaxExtraMinutes(value === 'auto' ? null : Number(value))}
          density="small"
          theme={segmentTheme}
          buttons={[
            { value: 'auto', label: t('planner.extraAuto'), accessibilityLabel: t('planner.extraAutoLabel') },
            ...EXTRA_CHOICES.map((minutes) => ({
              value: String(minutes),
              label: t('planner.extraMinutes', { minutes }),
              accessibilityLabel: t('planner.extraMinutesLabel', { minutes }),
            })),
          ]}
        />
      </View>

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
    </Panel>
  );
}

// Selected segments are navy-tinted rather than the default theme green.
const segmentTheme = { colors: { secondaryContainer: palette.mintLight, onSecondaryContainer: palette.navy } };

const styles = StyleSheet.create({
  trip: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.xs },
  points: { flex: 1, gap: tokens.spacing.sm },
  point: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  rail: { width: 22, alignItems: 'center', paddingTop: 16 },
  startDot: {
    width: 14, height: 14, borderRadius: 7, borderWidth: 3, borderColor: palette.navy, backgroundColor: palette.surface,
  },
  // Dotted join down to the destination pin.
  connector: {
    width: 0, height: 34, marginTop: 4, borderLeftWidth: 2, borderStyle: 'dashed', borderColor: palette.slate,
  },
  field: { flex: 1 },
  swap: { margin: 0 },
  locate: { alignSelf: 'flex-start', marginTop: -tokens.spacing.sm },
  option: { gap: tokens.spacing.sm },
  optionTitle: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.xs },
  optionLabel: { color: palette.navy, flex: 1 },
  segment: { minHeight: 44, justifyContent: 'center' },
  compareContent: { height: 52 },
  compareLabel: { fontSize: 16, fontWeight: '700' },
  hint: { color: palette.muted, textAlign: 'center' },
});
