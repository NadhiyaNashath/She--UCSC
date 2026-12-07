import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { LayoutAnimation, StyleSheet, View } from 'react-native';
import { Button, Icon, Text, TouchableRipple } from 'react-native-paper';

import type { Route, TimePeriodFilter } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { quieterTime } from '../utils/quieterTime';

interface ExposedRouteSupportProps {
  // The route on screen: its counts per time of day.
  route: Route | null;
  timePeriod: TimePeriodFilter;
  busy?: boolean;
  onCompareAt: (period: TimePeriodFilter) => void;
}

// Gap 4: shown when every route passes a reported area she could have avoided,
// and no longer route avoids them. No route can be offered that does, so the
// card says so, folded to one line, and opens to what can still help: another
// time of day with clearly fewer reports. Sharing is on the journey card, and
// police stations are on the map.
export function ExposedRouteSupport({ route, timePeriod, busy = false, onCompareAt }: ExposedRouteSupportProps) {
  const { t } = useTranslation('safety');
  const [open, setOpen] = useState(false);
  const quieter = quieterTime(route?.reportsByTime ?? null, timePeriod);
  const toggle = () => {
    LayoutAnimation.configureNext?.(LayoutAnimation.Presets.easeInEaseOut);
    setOpen((was) => !was);
  };

  return (
    <View style={styles.card} testID="exposed-route-support">
      <TouchableRipple onPress={toggle} accessibilityRole="button" accessibilityState={{ expanded: open }}
        borderless style={styles.headTouch} testID="exposed-toggle">
        <View style={styles.head}>
          <Icon source="alert-circle" size={22} color={tokens.colors.status.error} />
          <Text variant="labelLarge" style={[styles.title, styles.flex]}>{t('routes.noClearRouteTitle')}</Text>
          <Icon source={open ? 'chevron-up' : 'chevron-down'} size={22} color={palette.navy} />
        </View>
      </TouchableRipple>

      {open ? (
        <View style={styles.body} testID="exposed-details">
          <Text variant="bodySmall" style={styles.text}>{t('exposed.description')}</Text>

          {/* Another time of day, only when the counts clearly differ. */}
          {quieter ? (
            <View style={styles.item} testID="exposed-time">
              <Icon source="clock-outline" size={18} color={palette.navy} />
              <View style={styles.flex}>
                <Text variant="bodySmall" style={styles.text}>
                  {quieter.kind === 'other'
                    ? t('exposed.timeOther', {
                      when: t(`exposed.when.${quieter.period}`), count: quieter.count, chosen: quieter.chosenCount,
                    })
                    : t('exposed.timeSpread', {
                      busiest: t(`exposed.when.${quieter.busiest}`), busiestCount: quieter.busiestCount,
                      when: t(`exposed.when.${quieter.period}`), count: quieter.count,
                    })}
                </Text>
                <Text variant="bodySmall" style={styles.muted}>{t('exposed.timeCaveat')}</Text>
              </View>
            </View>
          ) : null}

          {quieter ? (
            <Button mode="contained-tonal" icon="refresh" buttonColor={palette.surface} textColor={palette.navy}
              style={styles.button} labelStyle={styles.label} disabled={busy}
              onPress={() => onCompareAt(quieter.period)} testID="exposed-compare-time">
              {t('exposed.compareAt', { when: t(`exposed.when.${quieter.period}`) })}
            </Button>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: tokens.radii.md, backgroundColor: palette.navySoft, overflow: 'hidden' },
  headTouch: { borderRadius: tokens.radii.md },
  head: {
    flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'center',
    paddingHorizontal: tokens.spacing.md, paddingVertical: tokens.spacing.sm,
  },
  body: { gap: tokens.spacing.sm, paddingHorizontal: tokens.spacing.md, paddingBottom: tokens.spacing.md },
  item: { flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'flex-start' },
  flex: { flex: 1, gap: 2 },
  title: { color: palette.navy, fontWeight: '700' },
  text: { color: palette.navy },
  muted: { color: palette.muted },
  button: { alignSelf: 'flex-start', borderRadius: tokens.radii.pill },
  label: { fontWeight: '700' },
});
