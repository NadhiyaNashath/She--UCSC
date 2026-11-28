import { StyleSheet, View } from 'react-native';
import { Icon, Text } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// Small building blocks for the safety map, so every section reads as one
// design: coloured pills, stat rows and meters.

type Tone = 'navy' | 'coral' | 'mint' | 'neutral' | 'accent';

const pillTones: Record<Tone, { background: string; icon: string; text: string }> = {
  navy: { background: palette.navy, icon: palette.onNavy, text: palette.onNavy },
  coral: { background: palette.coralSoft, icon: palette.coralDeep, text: palette.text },
  mint: { background: palette.mintLight, icon: palette.mintDeep, text: palette.text },
  neutral: { background: palette.navySoft, icon: palette.navy, text: palette.text },
  // The web app's warm accent tag: coral surface, always navy text (4.6:1).
  accent: { background: palette.coral, icon: palette.navy, text: palette.navy },
};

export function Pill({ label, icon, tone = 'neutral', testID }: {
  label: string; icon?: string; tone?: Tone; testID?: string;
}) {
  const colors = pillTones[tone];
  return (
    <View style={[styles.pill, { backgroundColor: colors.background }]} testID={testID}>
      {icon ? <Icon source={icon} size={16} color={colors.icon} /> : null}
      <Text variant="labelMedium" style={[styles.pillText, { color: colors.text }]}>{label}</Text>
    </View>
  );
}

export function InfoRow({ icon, text, color = palette.muted }: { icon: string; text: string; color?: string }) {
  return (
    <View style={styles.infoRow}>
      <Icon source={icon} size={18} color={color} />
      <Text variant="bodyMedium" style={styles.infoText}>{text}</Text>
    </View>
  );
}

// Three steps, always labelled in words beside it: colour never carries the meaning alone.
export function EvidenceMeter({ level, label }: { level: 'insufficient' | 'limited' | 'sufficient'; label: string }) {
  const filled = level === 'sufficient' ? 3 : level === 'limited' ? 2 : 1;
  return (
    <View style={styles.meter} accessible accessibilityLabel={label}>
      <View style={styles.meterBars}>
        {[1, 2, 3].map((step) => (
          <View key={step} style={[styles.meterBar, step <= filled && styles.meterBarFilled]} />
        ))}
      </View>
      <Text variant="labelMedium" style={styles.muted}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  pill: {
    flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start', gap: 6,
    paddingHorizontal: 10, paddingVertical: 4, borderRadius: tokens.radii.pill,
  },
  pillText: { fontWeight: '600' },
  muted: { color: palette.muted },
  infoRow: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  infoText: { flex: 1, color: palette.text },
  meter: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  meterBars: { flexDirection: 'row', gap: 4 },
  meterBar: { width: 26, height: 10, borderRadius: 5, backgroundColor: palette.border },
  meterBarFilled: { backgroundColor: palette.navy },
});
