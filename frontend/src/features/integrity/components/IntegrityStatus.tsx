import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';
import { Text } from 'react-native-paper';

import type { ReportHistoryResponse } from '../../../services/contracts/reporting';
import { tokens } from '../../../shared/theme/tokens';

type Report = ReportHistoryResponse['items'][number];

export function IntegrityStatus({ status }: { status: Report['integrity_status'] }) {
  const { t } = useTranslation('reporting');
  if (!status) return null;

  return (
    <View style={styles.container}>
      <Text variant="labelLarge" style={styles.label}>{t(`history.integrity.${status}.label`)}</Text>
      <Text variant="bodyMedium">{t(`history.integrity.${status}.description`)}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { gap: tokens.spacing.xs, padding: tokens.spacing.md,
    borderRadius: tokens.radii.sm, backgroundColor: tokens.colors.mintSoft },
  label: { color: tokens.colors.navy },
});
