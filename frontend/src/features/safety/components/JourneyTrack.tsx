import { StyleSheet, View } from 'react-native';
import { Icon } from 'react-native-paper';

import { palette } from '../constants/palette';

const MARKER = 24;
const DASHES = Array.from({ length: 14 }, (_, index) => index);

// The journey as a little road, echoing the one at the top of the tab: the part
// travelled turns mint, and the traveller moves along it to the destination pin.
export function JourneyTrack({ progress, label }: { progress: number; label: string }) {
  const share = Math.min(1, Math.max(0, progress));
  return (
    <View style={styles.track} accessible accessibilityRole="progressbar" accessibilityLabel={label}
      accessibilityValue={{ min: 0, max: 100, now: Math.round(share * 100) }} testID="journey-track">
      <View style={styles.lane}>
        <View style={styles.road}>
          <View style={styles.dashes}>
            {DASHES.map((dash) => <View key={dash} style={styles.dash} />)}
          </View>
          <View style={[styles.travelled, { width: `${share * 100}%` }]} />
        </View>
        <View style={styles.start} />
        {/* Kept wholly on the road at both ends. */}
        <View style={[styles.marker, { left: `${share * 100}%`, marginLeft: -MARKER * share }]}>
          <Icon source="navigation-variant" size={13} color={palette.navy} />
        </View>
      </View>
      <Icon source="map-marker" size={24} color={palette.coral} />
    </View>
  );
}

const styles = StyleSheet.create({
  track: { flexDirection: 'row', alignItems: 'center', gap: 2 },
  lane: { flex: 1, height: MARKER, justifyContent: 'center' },
  road: { height: 8, borderRadius: 4, overflow: 'hidden', backgroundColor: palette.navy, justifyContent: 'center' },
  dashes: { flexDirection: 'row', justifyContent: 'space-evenly' },
  dash: { width: 8, height: 2, borderRadius: 1, backgroundColor: 'rgba(255,255,255,0.7)' },
  travelled: { position: 'absolute', top: 0, bottom: 0, left: 0, backgroundColor: palette.mint },
  start: {
    position: 'absolute', left: 0, width: 14, height: 14, borderRadius: 7, backgroundColor: palette.mint,
    borderWidth: 3, borderColor: palette.surface,
  },
  marker: {
    position: 'absolute', width: MARKER, height: MARKER, borderRadius: MARKER / 2, alignItems: 'center',
    justifyContent: 'center', backgroundColor: palette.coral, borderWidth: 3, borderColor: palette.surface,
  },
});
