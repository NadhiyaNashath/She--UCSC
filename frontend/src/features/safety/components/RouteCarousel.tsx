import { useEffect, useRef, type ReactNode } from 'react';
import {
  ScrollView, StyleSheet, useWindowDimensions, View, type NativeScrollEvent, type NativeSyntheticEvent,
  type ScrollViewInstance,
} from 'react-native';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// How much of the next card shows at the edge, so it is clear there are more.
const PEEK = 36;
const GAP = tokens.spacing.sm;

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
      {/* Where you are among them; each card already says it to a screen reader. */}
      {ids.length > 1 ? (
        <View style={styles.dots} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
          {ids.map((id, index) => <View key={id} style={[styles.dot, index === selected && styles.dotOn]} />)}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  // Edge to edge, so cards slide off the screen rather than stop at a margin.
  wrap: { marginHorizontal: -tokens.spacing.lg, gap: tokens.spacing.sm },
  row: { paddingHorizontal: tokens.spacing.lg, gap: GAP },
  dots: { flexDirection: 'row', justifyContent: 'center', gap: 6 },
  dot: { width: 7, height: 7, borderRadius: 4, backgroundColor: palette.border },
  dotOn: { width: 20, backgroundColor: palette.navy },
});
