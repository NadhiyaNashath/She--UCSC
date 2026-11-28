import { useEffect, useState } from 'react';
import {
  AccessibilityInfo, Animated, Easing, Platform, ScrollView, StyleSheet, type StyleProp, type TextStyle,
} from 'react-native';
import { Text } from 'react-native-paper';

// A rest at each end, long enough to read the start, then an unhurried slide.
const PAUSE_MS = 1200;
const MS_PER_PIXEL = 35;

function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    let active = true;
    void AccessibilityInfo.isReduceMotionEnabled()?.then((value) => { if (active) setReduced(Boolean(value)); });
    const subscription = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduced);
    return () => {
      active = false;
      subscription?.remove();
    };
  }, []);
  return reduced;
}

// One line of text inside a small control. When it is wider than the room it
// has, it slides to its end and back, so the control keeps its size. With
// motion reduced on the device, it wraps onto two lines instead.
export function SlidingText({ children, style }: { children: string; style?: StyleProp<TextStyle> }) {
  const still = useReducedMotion();
  const [offset] = useState(() => new Animated.Value(0));
  const [room, setRoom] = useState(0);
  const [width, setWidth] = useState(0);
  const overflow = room > 0 ? Math.max(0, Math.round(width - room)) : 0;

  useEffect(() => {
    offset.setValue(0);
    if (still || overflow === 0) return undefined;
    const slide = (toValue: number) => Animated.timing(offset, {
      toValue, duration: overflow * MS_PER_PIXEL, delay: PAUSE_MS, easing: Easing.linear,
      useNativeDriver: Platform.OS !== 'web',
    });
    const loop = Animated.loop(Animated.sequence([slide(-overflow), slide(0)]));
    loop.start();
    return () => loop.stop();
  }, [offset, overflow, still]);

  if (still) {
    return <Text variant="labelMedium" style={[style, styles.wrapped]} numberOfLines={2}>{children}</Text>;
  }
  return (
    // A scroller only so the text can be its full width: it is never dragged,
    // and taps go to the control around it.
    <ScrollView horizontal scrollEnabled={false} showsHorizontalScrollIndicator={false} pointerEvents="none"
      style={styles.box} contentContainerStyle={styles.content} testID="sliding-text"
      onLayout={(event) => setRoom(event.nativeEvent.layout.width)}
      onContentSizeChange={(contentWidth) => setWidth(contentWidth)}>
      <Animated.View style={{ transform: [{ translateX: offset }] }}>
        <Text variant="labelMedium" style={style} numberOfLines={1}>{children}</Text>
      </Animated.View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  box: { flexGrow: 0, alignSelf: 'stretch' },
  // Short text sits in the middle.
  content: { flexGrow: 1, justifyContent: 'center' },
  wrapped: { textAlign: 'center', flexShrink: 1 },
});
