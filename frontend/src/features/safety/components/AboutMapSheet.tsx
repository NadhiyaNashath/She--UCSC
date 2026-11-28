import { useTranslation } from 'react-i18next';
import { Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { IconButton, Text } from 'react-native-paper';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { HotspotsResult } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { displayFont, palette } from '../constants/palette';
import { MapEvidenceNotice } from './MapEvidenceNotice';

interface AboutMapSheetProps {
  visible: boolean;
  onClose: () => void;
  result: HotspotsResult;
  walkingFollowsRoads: boolean;
}

// "About the map": slides up over the screen from the button at the end of the page, and closes by
// its button, a tap outside it, or the system back gesture.
export function AboutMapSheet({ visible, onClose, result, walkingFollowsRoads }: AboutMapSheetProps) {
  const { t } = useTranslation('safety');
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <View style={styles.backdrop}>
        {/* The close button says the same to screen readers. */}
        <Pressable style={styles.outside} onPress={onClose} testID="about-backdrop"
          accessibilityElementsHidden importantForAccessibility="no-hide-descendants" />
        <View style={[styles.sheet, { paddingBottom: insets.bottom + tokens.spacing.md }]}
          accessibilityViewIsModal>
          <View style={styles.header}>
            <Text variant="titleLarge" style={styles.title} accessibilityRole="header">{t('map.aboutTitle')}</Text>
            <IconButton icon="close" size={20} iconColor={palette.navy} containerColor={palette.navySoft}
              accessibilityLabel={t('map.closeAbout')} onPress={onClose} style={styles.close} />
          </View>
          <ScrollView contentContainerStyle={styles.body}>
            <MapEvidenceNotice result={result} walkingFollowsRoads={walkingFollowsRoads} />
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(20,48,72,0.45)' },
  outside: { flex: 1 },
  sheet: {
    maxHeight: '80%', backgroundColor: palette.surface, borderTopLeftRadius: 24, borderTopRightRadius: 24,
    paddingTop: tokens.spacing.sm,
  },
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingLeft: tokens.spacing.lg, paddingRight: tokens.spacing.sm,
  },
  title: { color: palette.navy, fontFamily: displayFont, fontWeight: '600' },
  close: { margin: 0 },
  body: { paddingHorizontal: tokens.spacing.lg, paddingTop: tokens.spacing.sm },
});
