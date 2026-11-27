import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FlatList, Modal, Pressable, StyleSheet, View } from 'react-native';
import { Icon, IconButton, Text, TextInput } from 'react-native-paper';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppButton } from '../../../shared/components/AppButton';
import { InfoNote } from '../../../shared/components/InfoNote';
import { tokens } from '../../../shared/theme/tokens';
import { type DistrictId, districts } from '../districts';

interface DistrictPickerProps {
  visible: boolean;
  selected?: string;
  notice?: string;
  onSelect: (id: DistrictId) => void;
  onClose: () => void;
  onOpenSos: () => void;
}

export function DistrictPicker({ visible, selected, notice, onSelect, onClose, onOpenSos }: DistrictPickerProps) {
  const { t } = useTranslation('reporting');
  const { t: tc } = useTranslation();
  const [query, setQuery] = useState('');
  const filteredDistricts = useMemo(() => {
    const normalizedQuery = query.trim().toLocaleLowerCase();
    return normalizedQuery
      ? districts.filter((district) => t(`districts.${district.id}`).toLocaleLowerCase().includes(normalizedQuery))
      : districts;
  }, [query, t]);

  useEffect(() => {
    if (!visible) setQuery('');
  }, [visible]);

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
      <SafeAreaView style={styles.safeArea}>
        <View style={styles.header}>
          <Text variant="titleLarge" style={styles.title} accessibilityRole="header">{t('when.districtTitle')}</Text>
          <IconButton icon="close" size={28} accessibilityLabel={tc('close')} onPress={onClose} />
        </View>
        <TextInput
          mode="outlined"
          value={query}
          onChangeText={setQuery}
          label={t('when.districtSearch')}
          accessibilityLabel={t('when.districtSearch')}
          autoCorrect={false}
          autoCapitalize="none"
          style={styles.search}
        />
        {notice ? <InfoNote text={notice} /> : null}
        <AppButton mode="text" onPress={onOpenSos}>{t('when.openSos')}</AppButton>
        <FlatList
          data={filteredDistricts}
          keyExtractor={(district) => district.id}
          renderItem={({ item }) => {
            const isSelected = item.id === selected;
            return (
              <Pressable
                accessibilityRole="radio"
                accessibilityState={{ checked: isSelected }}
                accessibilityLabel={t(`districts.${item.id}`)}
                onPress={() => { onSelect(item.id); }}
                style={({ pressed }) => [styles.row, pressed && styles.pressed]}
              >
                <Text variant="bodyLarge" style={styles.rowLabel}>{t(`districts.${item.id}`)}</Text>
                {isSelected ? <Icon source="check" size={24} color={tokens.colors.navy} /> : null}
              </Pressable>
            );
          }}
          ListEmptyComponent={<Text style={styles.empty}>{t('when.noDistrictResults')}</Text>}
        />
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: tokens.colors.screenBackground },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingLeft: tokens.spacing.lg,
    paddingRight: tokens.spacing.sm,
  },
  title: { flex: 1, color: tokens.colors.navy },
  search: { marginHorizontal: tokens.spacing.lg, marginBottom: tokens.spacing.sm, backgroundColor: tokens.colors.surface },
  empty: { padding: tokens.spacing.lg, color: tokens.colors.textSecondary },
  row: {
    minHeight: 56,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: tokens.spacing.lg,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: tokens.colors.border,
    backgroundColor: tokens.colors.surface,
  },
  pressed: { backgroundColor: tokens.colors.mintSoft },
  rowLabel: { flex: 1, color: tokens.colors.textPrimary },
});
