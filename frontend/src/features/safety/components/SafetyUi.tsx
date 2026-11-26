import type { PropsWithChildren, ReactNode } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { Icon, Text } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// Small building blocks for the safety map, so every section reads as one
// design: a panel with an icon header, coloured pills, and stat rows.

type Tone = 'navy' | 'coral' | 'mint' | 'neutral';

const pillTones: Record<Tone, { background: string; icon: string; text: string }> = {
  navy: { background: palette.navy, icon: palette.onNavy, text: palette.onNavy },
  coral: { background: palette.coralSoft, icon: palette.coralDeep, text: palette.text },
  mint: { background: palette.mintLight, icon: palette.mintDeep, text: palette.text },
  neutral: { background: palette.navySoft, icon: palette.navy, text: palette.text },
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

export function Panel({ title, subtitle, icon, iconTone = 'neutral', right, testID, style, children }:
PropsWithChildren<{
  title: string; subtitle?: string; icon: string; iconTone?: Tone; right?: ReactNode; testID?: string;
  style?: StyleProp<ViewStyle>;
}>) {
  const tone = pillTones[iconTone];
  return (
    <View style={[styles.panel, style]} testID={testID}>
      <View style={styles.panelHeader}>
        <View style={[styles.panelIcon, { backgroundColor: tone.background }]}>
          <Icon source={icon} size={22} color={tone.icon} />
        </View>
        <View style={styles.panelTitles}>
          <Text variant="titleMedium" style={styles.panelTitle} accessibilityRole="header">{title}</Text>
          {subtitle ? <Text variant="bodySmall" style={styles.muted}>{subtitle}</Text> : null}
        </View>
        {right}
      </View>
      {children}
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
  panel: {
    backgroundColor: palette.surface, borderRadius: tokens.radii.lg, padding: tokens.spacing.md,
    gap: tokens.spacing.md, borderWidth: 1, borderColor: palette.border, ...tokens.shadows.card,
  },
  panelHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  panelIcon: { width: 40, height: 40, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  panelTitles: { flex: 1, gap: 2 },
  panelTitle: { color: palette.navy, fontWeight: '700' },
  muted: { color: palette.muted },
  infoRow: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  infoText: { flex: 1, color: palette.text },
  meter: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  meterBars: { flexDirection: 'row', gap: 3 },
  meterBar: { width: 18, height: 6, borderRadius: 3, backgroundColor: palette.border },
  meterBarFilled: { backgroundColor: palette.navy },
});
