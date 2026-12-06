import { useState } from 'react';
import { useNavigation, useRoute } from '@react-navigation/native';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';
import MapView, { Marker } from 'react-native-maps';
import { tokens } from '../../../shared/theme/tokens';
import { AppButton } from '../../../shared/components/AppButton';

export function ReportLocationPickerScreen() {
  const { t } = useTranslation('reporting');
  const navigation = useNavigation<any>();
  const route = useRoute<any>();
  const start: { latitude: number; longitude: number } | undefined = route.params?.initial;
  const [coord, setCoord] = useState<{ latitude: number; longitude: number } | null>(start ?? null);
  // Zoomed in on a suggested place so she can check it; otherwise the wider Colombo view.
  const initial = start
    ? { ...start, latitudeDelta: 0.03, longitudeDelta: 0.03 }
    : { latitude: 6.9271, longitude: 79.8612, latitudeDelta: 0.5, longitudeDelta: 0.5 };
  return (
    <View style={{ flex: 1 }}>
      <MapView style={{ flex: 1 }} initialRegion={initial} onPress={(e) => setCoord(e.nativeEvent.coordinate)}>
        {coord ? <Marker coordinate={coord} draggable onDragEnd={(e) => setCoord(e.nativeEvent.coordinate)} /> : null}
      </MapView>
      <View style={styles.footer}>
        <AppButton mode="contained" disabled={!coord} onPress={() => {
          if (coord) {
            route.params?.onSelect?.(coord);
            navigation.goBack();
          }
        }}>{t('when.confirmLocation', 'Confirm')}</AppButton>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({ footer: { padding: tokens.spacing.md, backgroundColor: tokens.colors.surface } });
