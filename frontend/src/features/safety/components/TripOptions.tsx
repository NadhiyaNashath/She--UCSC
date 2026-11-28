import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button, Icon, Text, TouchableRipple } from 'react-native-paper';

import type { ExtraTime, RouteComparisonResult, TimePeriodFilter } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { BottomSheet } from './BottomSheet';

// The report screen's six periods, plus "any".
const periods: TimePeriodFilter[] = [
  'all', 'morning', 'afternoon', 'evening', 'night', 'late_night', 'unknown',
];

interface TripOptionsProps {
  timePeriod: TimePeriodFilter;
  // The period the device clock is in, marked so the default is not mistaken
  // for an arbitrary choice.
  currentPeriod: TimePeriodFilter;
  onChangeTime: (value: TimePeriodFilter) => void;
  // The compared routes, once there are some: they decide what can be asked for.
  comparison?: RouteComparisonResult;
  onChangeExtraTime: (extra: ExtraTime) => void;
  busy?: boolean;
}

// What shapes the map and the routes, side by side under the map: the time of
// day, and — only when it would change something — more time for fewer areas.
export function TripOptions({
  timePeriod, currentPeriod, onChangeTime, comparison, onChangeExtraTime, busy = false,
}: TripOptionsProps) {
  const { t } = useTranslation('safety');
  const [choosingTime, setChoosingTime] = useState(false);
  const hidden = comparison?.hiddenRoute ?? null;
  const longer = comparison !== undefined && comparison.extraTime !== 'default';
  const periodName = (period: TimePeriodFilter) => (period === currentPeriod
    ? t('timePeriod.nowLabel', { period: t(`timePeriod.${period}`) })
    : t(`timePeriod.${period}`));
  const back = () => onChangeExtraTime('default');

  return (
    <View style={styles.options} testID="trip-options">
      <View style={styles.row}>
        <Tile testID="time-select" icon="clock-outline" caption={t('timePeriod.label')}
          value={periodName(timePeriod)} trailing="chevron-down"
          accessibilityLabel={`${t('timePeriod.label')}: ${periodName(timePeriod)}`}
          onPress={() => setChoosingTime(true)} />
        {/* The real cost of the longer way, and one tap to see it. */}
        {hidden ? (
          <Tile testID="hidden-route" icon="timer-plus-outline" caption={t('options.fewerAreas')}
            value={t('options.showExtra', { minutes: hidden.extraMinutes })} trailing="chevron-right"
            accessibilityLabel={t('routes.extraChoice.hidden', { minutes: hidden.extraMinutes })}
            disabled={busy} onPress={() => onChangeExtraTime(hidden.extraTime)} />
        ) : longer ? (
          <Tile testID="longer-routes" icon="arrow-u-left-top" caption={t('options.longerRoutes')}
            value={t('options.back')} accessibilityLabel={t('routes.extraChoice.back')}
            disabled={busy} onPress={back} />
        ) : null}
      </View>
      {/* Still more to show, and already past the usual limit. */}
      {hidden && longer ? (
        <Button mode="text" compact textColor={palette.navy} disabled={busy} onPress={back}>
          {t('routes.extraChoice.back')}
        </Button>
      ) : null}

      <BottomSheet visible={choosingTime} title={t('timePeriod.label')} closeLabel={t('map.closeAbout')}
        onClose={() => setChoosingTime(false)}>
        {periods.map((period) => {
          const selected = period === timePeriod;
          return (
            <TouchableRipple key={period} testID={`time-option-${period}`} accessibilityRole="button"
              accessibilityState={{ selected }} style={[styles.choice, selected && styles.choiceSelected]}
              borderless onPress={() => { setChoosingTime(false); onChangeTime(period); }}>
              <View style={styles.choiceRow}>
                <Text variant="bodyLarge" style={[styles.value, styles.flex]}>{periodName(period)}</Text>
                {selected ? <Icon source="check" size={20} color={palette.navy} /> : null}
              </View>
            </TouchableRipple>
          );
        })}
      </BottomSheet>
    </View>
  );
}

function Tile({ icon, caption, value, trailing, accessibilityLabel, onPress, disabled = false, testID }: {
  icon: string; caption: string; value: string; trailing?: string; accessibilityLabel: string;
  onPress: () => void; disabled?: boolean; testID: string;
}) {
  return (
    <View style={[styles.tile, disabled && styles.disabled]}>
      <TouchableRipple onPress={onPress} disabled={disabled} accessibilityRole="button"
        accessibilityState={{ disabled }} accessibilityLabel={accessibilityLabel} testID={testID}>
        <View style={styles.tileRow}>
          <View style={styles.tileIcon}><Icon source={icon} size={18} color={palette.navy} /></View>
          <View style={styles.flex}>
            <Text variant="labelSmall" style={styles.caption} numberOfLines={2}>{caption}</Text>
            <Text variant="labelLarge" style={styles.value} numberOfLines={2}>{value}</Text>
          </View>
          {trailing ? <Icon source={trailing} size={18} color={palette.navy} /> : null}
        </View>
      </TouchableRipple>
    </View>
  );
}

const styles = StyleSheet.create({
  options: { gap: tokens.spacing.xs },
  row: { flexDirection: 'row', gap: tokens.spacing.sm },
  flex: { flex: 1 },
  tile: { flex: 1, borderRadius: 16, overflow: 'hidden', backgroundColor: palette.surface, ...tokens.shadows.card },
  disabled: { opacity: 0.6 },
  tileRow: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 10, paddingVertical: 8 },
  tileIcon: {
    width: 30, height: 30, borderRadius: 15, alignItems: 'center', justifyContent: 'center',
    backgroundColor: palette.mintLight,
  },
  caption: { color: palette.muted },
  value: { color: palette.navy, fontWeight: '700' },
  choice: { borderRadius: tokens.radii.md },
  choiceSelected: { backgroundColor: palette.mintLight },
  choiceRow: { flexDirection: 'row', alignItems: 'center', minHeight: 48, paddingHorizontal: tokens.spacing.md },
});
