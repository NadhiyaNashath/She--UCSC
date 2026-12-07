import { useMemo, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { LayoutAnimation, PanResponder, StyleSheet, View } from 'react-native';
import { Icon, Text, TouchableRipple } from 'react-native-paper';

import type { EmergencyContact } from '../../../services/contracts';
import { palette } from '../constants/palette';
import type { LiveJourney } from '../hooks/useLiveJourney';
import { JourneyPanel } from './JourneyPanel';

// How far a finger must travel up or down to count as a drag.
const DRAG_PX = 24;

interface JourneyDockProps {
  journey: LiveJourney;
  destinationLabel: string;
  contact: EmergencyContact | null;
  // The route options, tucked under the live card until it is dragged up.
  routes?: ReactNode;
  // Plan again from where she is, when an area is coming up.
  onReroute?: () => void;
}

// The fixed foot of the screen during a journey. Only the live card shows;
// dragging it up (or tapping its handle) brings the route options with it.
export function JourneyDock({ journey, destinationLabel, contact, routes = null, onReroute }: JourneyDockProps) {
  const { t } = useTranslation('safety');
  const [open, setOpen] = useState(false);
  const show = useMemo(() => (next: boolean) => {
    LayoutAnimation.configureNext?.(LayoutAnimation.Presets.easeInEaseOut);
    setOpen(next);
  }, []);
  // Claims only clearly vertical drags, so the card's buttons keep their taps.
  const drag = useMemo(() => PanResponder.create({
    onMoveShouldSetPanResponder: (_, move) => Math.abs(move.dy) > 10 && Math.abs(move.dy) > Math.abs(move.dx),
    onPanResponderRelease: (_, move) => {
      if (move.dy <= -DRAG_PX) show(true);
      else if (move.dy >= DRAG_PX) show(false);
    },
  }), [show]);
  const expandable = routes !== null;

  return (
    <View>
      <View {...(expandable ? drag.panHandlers : {})} testID="journey-drag">
        <JourneyPanel
          journey={journey}
          destinationLabel={destinationLabel}
          contact={contact}
          onReroute={onReroute}
          handle={expandable ? (
            <TouchableRipple onPress={() => show(!open)} accessibilityRole="button" hitSlop={8}
              accessibilityState={{ expanded: open }} testID="route-handle"
              accessibilityLabel={t(open ? 'journey.hideRoutes' : 'journey.showRoutes')}>
              <View style={styles.handle}>
                <View style={styles.bar} />
                {/* A filled pill naming the action, so it is plainly a button. */}
                <View style={styles.pill}>
                  <Icon source="directions-fork" size={16} color={palette.navy} />
                  <Text variant="labelLarge" style={styles.pillText}>
                    {t(open ? 'journey.hideRoutes' : 'journey.showRoutes')}
                  </Text>
                  <Icon source={open ? 'chevron-double-down' : 'chevron-double-up'} size={18} color={palette.navy} />
                </View>
              </View>
            </TouchableRipple>
          ) : null}
        />
      </View>
      {open ? routes : null}
    </View>
  );
}

const styles = StyleSheet.create({
  handle: { alignItems: 'center', gap: 4, marginTop: -3 },
  // The bar says the card can be dragged; the pill says what that brings.
  bar: { width: 40, height: 4, borderRadius: 2, backgroundColor: palette.border },
  pill: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 14, paddingVertical: 4,
    borderRadius: 999, backgroundColor: palette.mint,
  },
  pillText: { color: palette.navy, fontWeight: '700' },
});
