import { StyleSheet, View } from 'react-native';
import { Icon, Text } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { advicePoints, emphasised } from '../utils/adviceText';

// Route advice as something to scan rather than a paragraph: what to do, set
// apart, then each further point on its own, with the figures and route names
// picked out. The words are exactly those received.
export function AdviceText({ advice, leading, routeNames }: {
  advice: string;
  // True when the first point is the advice itself, written to the traveller.
  leading: boolean;
  routeNames: string[];
}) {
  const points = advicePoints(advice);
  const headline = leading && points.length > 1 ? points[0] : null;
  const words = (text: string) => emphasised(text, routeNames).map((part, index) => (part.strong
    ? <Text key={index} style={styles.strong}>{part.text}</Text> : part.text));

  return (
    <View style={styles.advice} testID="advice-text">
      {headline ? (
        <View style={styles.headline} testID="advice-headline">
          <Icon source="navigation-variant" size={20} color={palette.navy} />
          <Text variant="titleSmall" style={styles.headlineText}>{words(headline)}</Text>
        </View>
      ) : null}
      {(headline ? points.slice(1) : points).map((point, index) => (
        <View key={index} style={styles.point} testID="advice-point">
          {/* Drawn by the app, so the bullets look the same whoever wrote the words. */}
          <View style={styles.marker} accessibilityElementsHidden importantForAccessibility="no-hide-descendants" />
          <Text variant="bodyMedium" style={styles.pointText}>{words(point)}</Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  advice: { gap: tokens.spacing.sm },
  headline: {
    flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm, padding: tokens.spacing.sm,
    borderRadius: tokens.radii.md, backgroundColor: palette.mintLight,
  },
  headlineText: { flex: 1, color: palette.navy, lineHeight: 22 },
  point: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  // A round bullet, level with the middle of its point's first line.
  marker: { width: 7, height: 7, borderRadius: 4, marginTop: 8, marginHorizontal: 4, backgroundColor: palette.mintDeep },
  pointText: { flex: 1, color: palette.text, lineHeight: 22 },
  strong: { color: palette.navy, fontWeight: '700' },
});
