import { useTranslation } from 'react-i18next';
import { StyleSheet, View, type DimensionValue, type StyleProp, type ViewStyle } from 'react-native';
import { Icon, Text } from 'react-native-paper';
import Svg, { Circle, G, Path } from 'react-native-svg';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

export const JOURNEY_STEPS = ['plan', 'compare', 'travel', 'share'] as const;
export type JourneyStep = (typeof JOURNEY_STEPS)[number];
export type JourneyProgress = Record<JourneyStep, boolean>;

// The winding road from the SafeStep logo and web hero: a mint road beside a
// navy one, leading to the coral pin.
const ROAD = 'M-40 130 C 160 150 280 40 500 70 S 800 170 1000 100 S 1160 30 1260 50';
const PIN = { x: 1053, y: 81 };

// The drawing's box. It starts above zero so the whole pin shows, leaves room
// under the road for the step names, and keeps this shape at any width.
const BOX = { top: -40, width: 1200, height: 320 };

type Point = { x: number; y: number };

function cubic(a: Point, b: Point, c: Point, d: Point, count = 40): Point[] {
  return Array.from({ length: count + 1 }, (_, index) => {
    const t = index / count;
    const u = 1 - t;
    const mix = (key: 'x' | 'y') =>
      u * u * u * a[key] + 3 * u * u * t * b[key] + 3 * u * t * t * c[key] + t * t * t * d[key];
    return { x: mix('x'), y: mix('y') };
  });
}

// The middle of the road, from its start to the pin, as points.
const ROUTE: Point[] = [
  ...cubic({ x: -40, y: 130 }, { x: 160, y: 150 }, { x: 280, y: 40 }, { x: 500, y: 70 }),
  ...cubic({ x: 500, y: 70 }, { x: 720, y: 100 }, { x: 800, y: 170 }, { x: 1000, y: 100 }),
  PIN,
];

const onRoad = (x: number): Point => ROUTE.reduce(
  (best, point) => (Math.abs(point.x - x) < Math.abs(best.x - x) ? point : best), ROUTE[0]);

// Where each step stands along the road; the last one is the pin.
const STOPS: Record<JourneyStep, Point> = {
  plan: onRoad(150), compare: onRoad(450), travel: onRoad(750), share: PIN,
};

const toPath = (points: Point[]) =>
  points.map((p, index) => `${index === 0 ? 'M' : 'L'}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');

const across = (x: number): DimensionValue => `${(x / BOX.width) * 100}%`;
const down = (y: number): DimensionValue => `${((y - BOX.top) / BOX.height) * 100}%`;

// The tab's four features as stops on the road: plan, compare routes, travel
// with the live dot, share with a contact. The coral route is drawn as far as
// the traveller has got; finished stops are ticked and the next one is coral.
export function RoadArt({ done, style }: { done: JourneyProgress; style?: StyleProp<ViewStyle> }) {
  const { t } = useTranslation('safety');
  const next = JOURNEY_STEPS.find((step) => !done[step]) ?? null;
  const reached = STOPS[next ?? 'share'].x;
  const travelled = ROUTE.filter((point) => point.x <= reached);

  return (
    <View style={[styles.wrap, style]} testID="road-art">
      <View style={StyleSheet.absoluteFill} pointerEvents="none"
        accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
        <Svg width="100%" height="100%" viewBox={`0 ${BOX.top} ${BOX.width} ${BOX.height}`}
          preserveAspectRatio="xMidYMid meet">
          <Path d="M-40 205 C 200 225 300 125 520 145 S 820 245 1000 175 S 1160 95 1260 115"
            stroke={palette.mint} strokeWidth={56} strokeLinecap="round" opacity={0.7} fill="none" />
          <Path d={ROAD} stroke={palette.navy} strokeWidth={38} strokeLinecap="round" fill="none" />
          <Path d={toPath(travelled)} stroke={palette.coral} strokeWidth={10} strokeLinecap="round" fill="none" />
          <Path d={toPath(ROUTE)} stroke={palette.screen} strokeWidth={3} strokeLinecap="round"
            strokeDasharray="1 18" opacity={0.9} fill="none" />
          <G transform={`translate(${PIN.x} 22) scale(0.9)`}>
            <Path d="M0 66 C -26 34 -36 18 -36 0 a36 36 0 1 1 72 0 c0 18 -10 34 -36 66 z" fill={palette.coral} />
            <Circle cx={0} cy={0} r={12} fill={palette.screen} />
          </G>
        </Svg>
      </View>

      {JOURNEY_STEPS.map((step, index) => {
        const state = done[step] ? 'done' : step === next ? 'next' : 'todo';
        const name = t(`steps.${step}`);
        const point = STOPS[step];
        return (
          <View key={step} style={styles.layer} pointerEvents="none" accessible accessibilityRole="text"
            accessibilityLabel={`${index + 1}. ${name}${state === 'todo' ? '' : `, ${t(`steps.${state}`)}`}`}>
            {/* The last stop is the pin itself. */}
            {step === 'share' && state !== 'done' ? null : (
              <View style={[styles.stop, styles[state], { left: across(point.x), top: down(point.y) }]}>
                {state === 'done'
                  ? <Icon source="check" size={14} color={palette.navy} />
                  : <Text style={styles.number}>{index + 1}</Text>}
              </View>
            )}
            <View style={[styles.labelSlot, { left: across(point.x), top: down(205) }]}>
              <View style={[styles.label, state === 'next' && styles.labelNext]}>
                <Text variant="labelMedium" style={styles.labelText} numberOfLines={1}>{name}</Text>
              </View>
            </View>
          </View>
        );
      })}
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

const STOP = 26;
const SLOT = 84;

const styles = StyleSheet.create({
  wrap: { width: '100%', aspectRatio: BOX.width / BOX.height },
  layer: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0 },
  stop: {
    position: 'absolute', width: STOP, height: STOP, marginLeft: -STOP / 2, marginTop: -STOP / 2,
    borderRadius: STOP / 2, alignItems: 'center', justifyContent: 'center', ...tokens.shadows.card,
  },
  done: { backgroundColor: palette.mint },
  next: { backgroundColor: palette.coral, transform: [{ scale: 1.2 }] },
  todo: { backgroundColor: palette.surface },
  number: { color: palette.navy, fontWeight: '800', fontSize: 12, lineHeight: 16 },
  labelSlot: { position: 'absolute', width: SLOT, marginLeft: -SLOT / 2, alignItems: 'center' },
  label: {
    paddingHorizontal: 10, paddingVertical: 2, borderRadius: tokens.radii.pill, backgroundColor: palette.surface,
    ...tokens.shadows.card,
  },
  labelNext: { backgroundColor: palette.coral },
  labelText: { color: palette.navy, fontWeight: '700' },
});
