import { useEffect, useRef, type ReactNode } from 'react';
import {
  ScrollView, StyleSheet, useWindowDimensions, View, type NativeScrollEvent, type NativeSyntheticEvent,
  type ScrollViewInstance,
} from 'react-native';
import Svg, { Defs, LinearGradient, Rect, Stop } from 'react-native-svg';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// How much of the next card shows at the edge, so it is clear there are more.
const PEEK = 36;
const GAP = tokens.spacing.sm;
// How far in from the screen's edge a neighbouring card fades out.
const FADE = PEEK + tokens.spacing.sm;

// The route options side by side. Swiping to a card chooses that route, so the
// map follows; choosing a route on the map brings its card into view.
export function RouteCarousel({ ids, selectedId, onSelect, children }: {
  ids: string[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  children: ReactNode[];
}) {
  const { width } = useWindowDimensions();
  const cardWidth = Math.max(220, width - tokens.spacing.lg * 2 - PEEK);
  const interval = cardWidth + GAP;
  const scroll = useRef<ScrollViewInstance>(null);
  const selected = Math.max(0, ids.indexOf(selectedId ?? ''));

  useEffect(() => {
    scroll.current?.scrollTo?.({ x: selected * interval, animated: true });
  }, [interval, selected]);

  const settle = (event: NativeSyntheticEvent<NativeScrollEvent>) => {
    const index = Math.round(event.nativeEvent.contentOffset.x / interval);
    const id = ids[Math.min(ids.length - 1, Math.max(0, index))];
    if (id && id !== selectedId) onSelect(id);
  };

  return (
    <View style={styles.wrap}>
      <View>
        <ScrollView
          ref={scroll}
          horizontal
          showsHorizontalScrollIndicator={false}
          snapToInterval={interval}
          decelerationRate="fast"
          disableIntervalMomentum
          onMomentumScrollEnd={settle}
          contentContainerStyle={styles.row}
          testID="route-carousel"
        >
          {children.map((child, index) => (
            <View key={ids[index]} style={{ width: cardWidth }}>{child}</View>
          ))}
        </ScrollView>
        {/* Only on a side with a card beyond it, so the chosen one stays clear. */}
        {selected > 0 ? <EdgeFade side="left" /> : null}
        {selected < ids.length - 1 ? <EdgeFade side="right" /> : null}
      </View>
      {/* Where you are among them; each card already says it to a screen reader. */}
      {ids.length > 1 ? (
        <View style={styles.dots} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
          {ids.map((id, index) => <View key={id} style={[styles.dot, index === selected && styles.dotOn]} />)}
        </View>
      ) : null}
    </View>
  );
}

// A neighbouring card softens into the tray's own colour at the screen's edge,
// showing there is more without a hard cut. Taps and swipes pass through it.
function EdgeFade({ side }: { side: 'left' | 'right' }) {
  const id = `route-fade-${side}`;
  // Solid at the screen's edge, clear towards the middle.
  const [start, end] = side === 'left' ? [1, 0] : [0, 1];
  return (
    <View style={[styles.fade, side === 'left' ? styles.fadeLeft : styles.fadeRight]} pointerEvents="none"
      testID={id} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Svg width="100%" height="100%">
        <Defs>
          <LinearGradient id={id} x1="0" y1="0" x2="1" y2="0">
            <Stop offset="0" stopColor={palette.surface} stopOpacity={start} />
            <Stop offset="1" stopColor={palette.surface} stopOpacity={end} />
          </LinearGradient>
        </Defs>
        <Rect x="0" y="0" width="100%" height="100%" fill={`url(#${id})`} />
      </Svg>
    </View>
  );
}

const styles = StyleSheet.create({
  // Edge to edge, so cards slide off the screen rather than stop at a margin.
  wrap: { marginHorizontal: -tokens.spacing.lg, gap: tokens.spacing.sm },
  row: { paddingHorizontal: tokens.spacing.lg, gap: GAP },
  fade: { position: 'absolute', top: 0, bottom: 0, width: FADE },
  fadeLeft: { left: 0 },
  fadeRight: { right: 0 },
  dots: { flexDirection: 'row', justifyContent: 'center', gap: 6 },
  dot: { width: 7, height: 7, borderRadius: 4, backgroundColor: palette.border },
  dotOn: { width: 20, backgroundColor: palette.navy },
});
