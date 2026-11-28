import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button } from 'react-native-paper';

import type { ExtraTime, RouteComparisonResult, TimePeriodFilter } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { BottomSheet } from './BottomSheet';
import { OptionTile, SheetChoice } from './OptionTile';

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
  // Past the usual limit, and the usual one would show less: a way back.
  const usualMinutes = comparison?.extraTimeLimits?.default;
  const longer = comparison !== undefined && comparison.extraTime !== 'default'
    && (usualMinutes === undefined || comparison.routes.some((route) => Math.round(route.extraDurationSeconds / 60) > usualMinutes));
  const periodName = (period: TimePeriodFilter) => (period === currentPeriod
    ? t('timePeriod.nowLabel', { period: t(`timePeriod.${period}`) })
    : t(`timePeriod.${period}`));
  const back = () => onChangeExtraTime('default');

  return (
    <View style={styles.options} testID="trip-options">
      <View style={styles.row}>
        <OptionTile style={styles.tile} testID="time-select"
          icon="clock-outline" caption={t('timePeriod.label')}
          value={periodName(timePeriod)} trailing="chevron-down"
          accessibilityLabel={`${t('timePeriod.label')}: ${periodName(timePeriod)}`}
          onPress={() => setChoosingTime(true)} />
        {/* The real cost of the longer way, and one tap to see it. */}
        {hidden ? (
          <OptionTile style={styles.tile} testID="hidden-route"
            icon="timer-plus-outline" caption={t('options.fewerAreas')}
            value={t('options.showExtra', { minutes: hidden.extraMinutes })} trailing="chevron-right"
            accessibilityLabel={t('routes.extraChoice.hidden', { minutes: hidden.extraMinutes })}
            disabled={busy} onPress={() => onChangeExtraTime(hidden.extraTime)} />
        ) : longer ? (
          <OptionTile style={styles.tile} testID="longer-routes"
            icon="arrow-u-left-top" caption={t('options.longerRoutes')}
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
        {periods.map((period) => (
          <SheetChoice key={period} testID={`time-option-${period}`} label={periodName(period)}
            selected={period === timePeriod}
            onPress={() => { setChoosingTime(false); onChangeTime(period); }} />
        ))}
      </BottomSheet>
    </View>
  );
}

const styles = StyleSheet.create({
  options: { gap: tokens.spacing.xs },
  row: { flexDirection: 'row', gap: tokens.spacing.sm },
  tile: { flex: 1 },
});
