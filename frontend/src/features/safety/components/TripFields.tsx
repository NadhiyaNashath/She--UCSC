import { StyleSheet, View } from 'react-native';
import { useTranslation } from 'react-i18next';
import { Icon, IconButton } from 'react-native-paper';

import type { PlaceSuggestion } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import type { PlannerPoint, PlannerTarget } from './JourneyPlanner';
import { PlaceSearchField } from './PlaceSearchField';

interface TripFieldsProps {
  origin: PlannerPoint | null;
  destination: PlannerPoint | null;
  isLocating: boolean;
  onSelectPlace: (target: PlannerTarget, place: PlaceSuggestion) => void;
  onClearPoint: (target: PlannerTarget) => void;
  onUseCurrentLocation: () => void;
  onSwap: () => void;
}

// From and To, in the same card as the floating places: a mint stop joined to
// the coral destination, a thin line between the rows, current location in the
// start row and swap in the destination row.
export function TripFields({
  origin, destination, isLocating, onSelectPlace, onClearPoint, onUseCurrentLocation, onSwap,
}: TripFieldsProps) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.card}>
      <View style={styles.row}>
        {/* Each rail cell is one input high, so the stops stay level when
            suggestions open beneath. */}
        <View style={styles.rail}>
          <View style={[styles.stop, styles.stopStart]}><View style={styles.stopCore} /></View>
          <View style={[styles.connector, styles.connectorBelow]} />
        </View>
        <View style={styles.field}>
          <PlaceSearchField
            label={t('planner.start')}
            testID="planner-origin"
            value={origin?.label ?? ''}
            placeholder={t('planner.searchPlaceholder')}
            onSelect={(place) => onSelectPlace('origin', place)}
            onClear={() => onClearPoint('origin')}
            onUseCurrentLocation={onUseCurrentLocation}
            locating={isLocating}
          />
        </View>
      </View>
      <View style={styles.divider} />
      <View style={styles.row}>
        <View style={styles.rail}>
          <View style={[styles.connector, styles.connectorAbove]} />
          <View style={[styles.stop, styles.stopEnd]}>
            <Icon source="map-marker" size={13} color={palette.navy} />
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
            // As in map apps, the swap control lives inside the input.
            trailing={
              <IconButton
                icon="swap-vertical"
                iconColor={palette.navy}
                size={20}
                accessibilityLabel={t('planner.swap')}
                disabled={!origin && !destination}
                onPress={onSwap}
                style={styles.swap}
              />
            }
          />
        </View>
      </View>
    </View>
  );
}

const ROW = 40;
const STOP = 20;
const EDGE = (ROW - STOP) / 2;

const styles = StyleSheet.create({
  card: {
    borderRadius: 20, backgroundColor: palette.surface, borderWidth: 1.5, borderColor: palette.mint,
    paddingLeft: tokens.spacing.md, paddingRight: tokens.spacing.xs,
    ...tokens.shadows.card,
  },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.xs },
  rail: { width: STOP, height: ROW, alignItems: 'center', justifyContent: 'center' },
  stop: { width: STOP, height: STOP, borderRadius: STOP / 2, alignItems: 'center', justifyContent: 'center' },
  stopStart: { backgroundColor: palette.mint },
  stopEnd: { backgroundColor: palette.coral },
  stopCore: { width: 6, height: 6, borderRadius: 3, backgroundColor: palette.navy },
  // The road between the two stops, one half in each row.
  connector: { position: 'absolute', width: 2, height: EDGE - 2, borderRadius: 1, backgroundColor: palette.mint },
  connectorBelow: { bottom: 0 },
  connectorAbove: { top: 0 },
  divider: {
    height: StyleSheet.hairlineWidth, marginLeft: STOP + tokens.spacing.md, backgroundColor: palette.border,
  },
  field: { flex: 1 },
  swap: { margin: 0, width: 32, height: 32 },
});
