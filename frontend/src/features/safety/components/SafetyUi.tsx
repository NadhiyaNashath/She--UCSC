import type { PropsWithChildren, ReactNode } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { displayFont, palette } from '../constants/palette';
import { Scribble } from './RoadArt';

// Small building blocks for the safety map, so every section reads as one
// design: a panel with an icon header, coloured pills, and stat rows.

type Tone = 'navy' | 'coral' | 'mint' | 'neutral' | 'accent';

const pillTones: Record<Tone, { background: string; icon: string; text: string }> = {
  navy: { background: palette.navy, icon: palette.onNavy, text: palette.onNavy },
  coral: { background: palette.coralSoft, icon: palette.coralDeep, text: palette.text },
  mint: { background: palette.mintLight, icon: palette.mintDeep, text: palette.text },
  neutral: { background: palette.navySoft, icon: palette.navy, text: palette.text },
  // The web app's warm accent tag: coral surface, always navy text (4.6:1).
  accent: { background: palette.coral, icon: palette.navy, text: palette.navy },
};

const disclosureWash: Record<Tone, string> = {
  navy: palette.navySoft, neutral: palette.navySoft, coral: palette.coralSoft, mint: palette.mintSoft,
  accent: palette.coralSoft,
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

// A serif section title with the coral underline, like "Plan a journey".
export function SectionHeading({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <View style={styles.heading}>
      <Text variant="headlineSmall" style={styles.headingTitle} accessibilityRole="header">{title}</Text>
      <Scribble />
      {subtitle ? <Text variant="bodyMedium" style={styles.muted}>{subtitle}</Text> : null}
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

// A quiet row that opens and closes extra detail, so a section shows its
// essentials and keeps the rest one tap away.
export function Disclosure({ label, icon, open, onToggle, count, testID, tone = 'neutral', children }:
PropsWithChildren<{
  label: string; icon: string; open: boolean; onToggle: () => void; count?: number; testID?: string; tone?: Tone;
}>) {
  const wash = { backgroundColor: disclosureWash[tone] };
  return (
    <View>
    <TouchableRipple
      onPress={onToggle}
      accessibilityRole="button"
      accessibilityState={{ expanded: open }}
      accessibilityLabel={label}
      borderless={false}
      style={[styles.disclosure, wash, open && styles.disclosureOpen]}
      testID={testID}
    >
      <View style={styles.disclosureRow}>
        <Icon source={icon} size={18} color={palette.navy} />
        <Text variant="labelLarge" style={styles.disclosureLabel}>{label}</Text>
        {count !== undefined ? (
          <View style={styles.count}><Text variant="labelSmall" style={styles.countText}>{count}</Text></View>
        ) : null}
        <Icon source={open ? 'chevron-up' : 'chevron-down'} size={20} color={palette.navy} />
      </View>
    </TouchableRipple>
    {open ? <View style={[styles.disclosureBody, wash]}>{children}</View> : null}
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
  heading: { gap: 2 },
  headingTitle: { color: palette.navy, fontFamily: displayFont, fontWeight: '600' },
  // A section sits straight on the screen: spacing and its heading separate it.
  panel: { gap: tokens.spacing.md },
  panelHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  panelIcon: { width: 40, height: 40, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  panelTitles: { flex: 1, gap: 2 },
  panelTitle: { color: palette.navy, fontFamily: displayFont, fontWeight: '600', fontSize: 19 },
  muted: { color: palette.muted },
  infoRow: { flexDirection: 'row', alignItems: 'flex-start', gap: tokens.spacing.sm },
  infoText: { flex: 1, color: palette.text },
  disclosure: {
    borderRadius: tokens.radii.md, backgroundColor: palette.navySoft, paddingHorizontal: tokens.spacing.md,
    minHeight: 44, justifyContent: 'center',
  },
  disclosureOpen: { borderBottomLeftRadius: 0, borderBottomRightRadius: 0 },
  disclosureRow: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm, paddingVertical: 10 },
  disclosureLabel: { flex: 1, color: palette.navy, fontWeight: '700' },
  count: {
    minWidth: 24, paddingHorizontal: 6, height: 22, borderRadius: 11, backgroundColor: palette.navy,
    alignItems: 'center', justifyContent: 'center',
  },
  countText: { color: palette.onNavy, fontWeight: '700' },
  // The opened detail sits flush under its row, in the same wash.
  disclosureBody: {
    paddingHorizontal: tokens.spacing.md, paddingBottom: tokens.spacing.md, paddingTop: tokens.spacing.xs, gap: tokens.spacing.sm,
    backgroundColor: palette.navySoft, borderBottomLeftRadius: tokens.radii.md, borderBottomRightRadius: tokens.radii.md,
  },
  meter: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  meterBars: { flexDirection: 'row', gap: 4 },
  meterBar: { width: 26, height: 10, borderRadius: 5, backgroundColor: palette.border },
  meterBarFilled: { backgroundColor: palette.navy },
});
