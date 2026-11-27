import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import Svg, { Circle, G, Path } from 'react-native-svg';

import { palette } from '../constants/palette';

// The winding road from the SafeStep logo and web hero: a mint road beside a
// navy one, a coral route down the middle, and the coral pin it leads to.
// Purely ornamental, so hidden from screen readers.
const ROAD = 'M-40 130 C 160 150 280 40 500 70 S 800 170 1000 100 S 1160 30 1260 50';
const ROUTE = 'M-40 130 C 160 150 280 40 500 70 S 800 170 1000 100 L 1053 81';

// The drawing's box: it starts above zero so the whole pin shows (its top is
// at y = -10), and the art keeps this shape at any width, so nothing is cut off.
const BOX = { top: -20, width: 1200, height: 270 };

export function RoadArt({ style }: { style?: StyleProp<ViewStyle> }) {
  return (
    <View style={[styles.wrap, style]} pointerEvents="none" testID="road-art"
      accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Svg width="100%" height="100%" viewBox={`0 ${BOX.top} ${BOX.width} ${BOX.height}`}
        preserveAspectRatio="xMidYMid meet">
        <Path d="M-40 205 C 200 225 300 125 520 145 S 820 245 1000 175 S 1160 95 1260 115"
          stroke={palette.mint} strokeWidth={56} strokeLinecap="round" opacity={0.7} fill="none" />
        <Path d={ROAD} stroke={palette.navy} strokeWidth={38} strokeLinecap="round" fill="none" />
        <Path d={ROUTE} stroke={palette.coral} strokeWidth={7} strokeLinecap="round" fill="none" />
        <Path d={ROUTE} stroke={palette.screen} strokeWidth={2.5} strokeLinecap="round"
          strokeDasharray="1 16" opacity={0.9} fill="none" />
        <G transform="translate(1053 22) scale(0.9)">
          <Path d="M0 66 C -26 34 -36 18 -36 0 a36 36 0 1 1 72 0 c0 18 -10 34 -36 66 z" fill={palette.coral} />
          <Circle cx={0} cy={0} r={12} fill={palette.screen} />
        </G>
        {/* The traveller, partway along. */}
        <Circle cx={500} cy={70} r={22} fill={palette.coral} opacity={0.35} />
        <Circle cx={500} cy={70} r={12} fill={palette.coral} stroke={palette.screen} strokeWidth={4} />
      </Svg>
    </View>
  );
}

// The hand-drawn coral underline the web hero puts under its key phrase.
export function Scribble({ width = 132 }: { width?: number }) {
  return (
    <View pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Svg width={width} height={12} viewBox="0 0 200 12" preserveAspectRatio="none">
        <Path d="M2 8 C 30 2, 55 11, 85 6 S 150 2, 198 7" fill="none" stroke={palette.coral}
          strokeWidth={4} strokeLinecap="round" />
      </Svg>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { width: '100%', aspectRatio: BOX.width / BOX.height, overflow: 'hidden' },
});
