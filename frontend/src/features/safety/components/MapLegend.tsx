import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Text } from 'react-native-paper';

import { tokens } from '../../../shared/theme/tokens';
import { palette } from '../constants/palette';

// The key under the map. Every mark is named in words next to its swatch.
export function MapLegend({ showRoutes, showLive }: { showRoutes: boolean; showLive: boolean }) {
  const { t } = useTranslation('safety');
  return (
    <View style={styles.row} testID="map-legend">
      <Item swatch={<View style={styles.area} />} label={t('map.legend.area')} />
      {showRoutes ? (
        <>
          <Item swatch={<View style={[styles.line, { backgroundColor: palette.navy }]} />}
            label={t('map.legend.selectedRoute')} />
          <Item swatch={<View style={[styles.line, { backgroundColor: palette.slate }]} />}
            label={t('map.legend.otherRoute')} />
        </>
      ) : null}
      {showLive ? <Item swatch={<View style={styles.you} />} label={t('map.legend.you')} /> : null}
    </View>
  );
}

function Item({ swatch, label }: { swatch: React.ReactNode; label: string }) {
  return (
    <View style={styles.item}>
      {swatch}
      <Text variant="labelMedium" style={styles.label}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', columnGap: tokens.spacing.md, rowGap: tokens.spacing.xs },
  item: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 5,
    borderRadius: tokens.radii.pill, backgroundColor: palette.mintSoft,
  },
  label: { color: palette.navy },
  area: {
    width: 14, height: 14, borderRadius: 7, backgroundColor: `${palette.coral}66`,
    borderWidth: 2, borderColor: palette.coralDeep,
  },
  line: { width: 20, height: 4, borderRadius: 2 },
  you: { width: 12, height: 12, borderRadius: 6, backgroundColor: palette.navy, borderWidth: 2, borderColor: palette.surface },
});
