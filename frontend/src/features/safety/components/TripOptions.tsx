import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Button } from 'react-native-paper';

import type { ExtraTime, RouteComparisonResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { OptionTile } from './OptionTile';

interface TripOptionsProps {
  // The compared routes, once there are some: they decide what can be asked for.
  comparison?: RouteComparisonResult;
  onChangeExtraTime: (extra: ExtraTime) => void;
  busy?: boolean;
}

// Under the map, and only when it would change something: more time for fewer
// areas, or the way back to shorter routes.
export function TripOptions({ comparison, onChangeExtraTime, busy = false }: TripOptionsProps) {
  const { t } = useTranslation('safety');
  const hidden = comparison?.hiddenRoute ?? null;
  // Past the usual limit, and the usual one would show less: a way back.
  const usualMinutes = comparison?.extraTimeLimits?.default;
  const longer = comparison !== undefined && comparison.extraTime !== 'default'
    && (usualMinutes === undefined || comparison.routes.some((route) => Math.round(route.extraDurationSeconds / 60) > usualMinutes));
  const back = () => onChangeExtraTime('default');
  if (!hidden && !longer) return null;

  return (
    <View style={styles.options} testID="trip-options">
      {/* The real cost of the longer way, and one tap to see it. */}
      {hidden ? (
        <OptionTile testID="hidden-route"
          icon="timer-plus-outline" caption={t('options.fewerAreas')}
          value={t('options.showExtra', { minutes: hidden.extraMinutes })} trailing="chevron-right"
          accessibilityLabel={t('routes.extraChoice.hidden', { minutes: hidden.extraMinutes })}
          disabled={busy} onPress={() => onChangeExtraTime(hidden.extraTime)} />
      ) : (
        <OptionTile testID="longer-routes"
          icon="arrow-u-left-top" caption={t('options.longerRoutes')}
          value={t('options.back')} accessibilityLabel={t('routes.extraChoice.back')}
          disabled={busy} onPress={back} />
      )}
      {/* Still more to show, and already past the usual limit. */}
      {hidden && longer ? (
        <Button mode="text" compact textColor={palette.navy} disabled={busy} onPress={back}>
          {t('routes.extraChoice.back')}
        </Button>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  options: { gap: tokens.spacing.xs },
});
