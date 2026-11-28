import { useEffect, useState } from 'react';
import { Animated, StyleSheet, View } from 'react-native';
import { Icon, Text } from 'react-native-paper';

import type { EmergencyContact } from '../../../services/contracts';
import { palette } from '../constants/palette';

const SIZE = 36;

// The contact's initial. While they can see the journey, a mint ring ripples out
// from it, like the dot on their own map.
export function LiveAvatar({ contact, live = false }: { contact: EmergencyContact | null; live?: boolean }) {
  const [pulse] = useState(() => new Animated.Value(0));
  useEffect(() => {
    if (!live) return undefined;
    const ripple = Animated.loop(Animated.timing(pulse, { toValue: 1, duration: 1600, useNativeDriver: true }));
    ripple.start();
    return () => ripple.stop();
  }, [live, pulse]);

  return (
    <View style={styles.wrap} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {live ? (
        <Animated.View style={[styles.ripple, {
          opacity: pulse.interpolate({ inputRange: [0, 1], outputRange: [0.7, 0] }),
          transform: [{ scale: pulse.interpolate({ inputRange: [0, 1], outputRange: [1, 1.5] }) }],
        }]} />
      ) : null}
      <View style={[styles.face, live && styles.faceLive]}>
        {contact
          ? <Text variant="titleMedium" style={styles.initial}>{contact.name.trim().charAt(0).toUpperCase()}</Text>
          : <Icon source="account-heart-outline" size={20} color={palette.navy} />}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { width: SIZE, height: SIZE, alignItems: 'center', justifyContent: 'center' },
  ripple: { position: 'absolute', width: SIZE, height: SIZE, borderRadius: SIZE / 2, backgroundColor: palette.mint },
  face: {
    width: SIZE - 2, height: SIZE - 2, borderRadius: SIZE / 2, alignItems: 'center', justifyContent: 'center',
    backgroundColor: palette.surface,
  },
  faceLive: { borderWidth: 3, borderColor: palette.mint },
  initial: { color: palette.navy, fontWeight: '700' },
});
