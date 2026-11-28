import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet } from 'react-native';
import { Text } from 'react-native-paper';

import type { ExtraTime, TravelMode } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';
import { BottomSheet } from './BottomSheet';
import { OptionTile, SheetChoice } from './OptionTile';

const choices: ExtraTime[] = ['default', 'more', 'any'];

// The most extra time the traveller will give for a route nearer fewer reports,
// asked with the journey. The minutes named per mode are the server's limits
// (EXTRA_TIME_LIMITS); where a trip falls inside them depends on its length.
export function ExtraTimeSelect({ value, mode, onChange }: {
  value: ExtraTime; mode: TravelMode; onChange: (value: ExtraTime) => void;
}) {
  const { t } = useTranslation('safety');
  const [choosing, setChoosing] = useState(false);
  const detail = (choice: ExtraTime) =>
    t(choice === 'any' ? 'extraTime.noLimit' : `extraTime.detail.${mode}.${choice}`);
  const shown = `${t(`extraTime.${value}`)} · ${detail(value)}`;

  return (
    <>
      <OptionTile testID="extra-time-select" icon="timer-plus-outline" caption={t('extraTime.label')}
        value={shown} trailing="chevron-down" accessibilityLabel={`${t('extraTime.label')}: ${shown}`}
        onPress={() => setChoosing(true)} />
      <BottomSheet visible={choosing} title={t('extraTime.label')} closeLabel={t('map.closeAbout')}
        onClose={() => setChoosing(false)}>
        <Text variant="bodyMedium" style={styles.intro}>{t('extraTime.intro')}</Text>
        {choices.map((choice) => (
          <SheetChoice key={choice} testID={`extra-time-option-${choice}`} label={t(`extraTime.${choice}`)}
            detail={detail(choice)} selected={choice === value}
            onPress={() => { setChoosing(false); onChange(choice); }} />
        ))}
      </BottomSheet>
    </>
  );
}

const styles = StyleSheet.create({
  intro: { color: palette.muted, marginBottom: tokens.spacing.sm },
});
