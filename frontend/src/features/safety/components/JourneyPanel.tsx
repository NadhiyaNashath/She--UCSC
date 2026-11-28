import { useTranslation } from 'react-i18next';
import { Share, StyleSheet, View } from 'react-native';
import { Button, Icon, Text } from 'react-native-paper';

import type { EmergencyContact, ShareSession } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { openSmsDraft } from '../../emergency/sms';
import { palette } from '../constants/palette';
import type { LiveJourney } from '../hooks/useLiveJourney';

// The live journey, once started (the start button itself floats on the map).
interface JourneyPanelProps {
  journey: LiveJourney;
  destinationLabel: string;
  // The primary emergency contact (first in the list), if there is one.
  contact: EmergencyContact | null;
}

function minutes(seconds: number) {
  return Math.max(1, Math.round(seconds / 60));
}

export function JourneyPanel({ journey, destinationLabel, contact }: JourneyPanelProps) {
  const { t, i18n } = useTranslation('safety');
  const clock = (iso: string) => new Date(iso).toLocaleTimeString(i18n.language, { hour: '2-digit', minute: '2-digit' });
  const message = (share: ShareSession) => t('journey.shareMessage', {
    destination: destinationLabel || t('planner.end'), time: clock(share.expiresAt), url: share.trackingUrl,
  });

  const sendToContact = async (share: ShareSession) => {
    if (!contact) return;
    // A draft, never a silent send: she sees the message and the link first.
    await openSmsDraft(contact.phone, message(share)).catch(() => undefined);
  };
  const shareElsewhere = async (share: ShareSession) => {
    // A dismissed share sheet is not an error.
    await Share.share({ title: t('journey.shareTitle'), message: message(share) }).catch(() => undefined);
  };
  const startSharing = async () => {
    const created = await journey.startSharing();
    if (created && contact) await sendToContact(created);
  };

  const { share } = journey;
  // Metres up close; from a kilometre on, kilometres to one decimal.
  const metres = journey.remainingMeters === null ? null : Math.round(journey.remainingMeters);
  const distance = journey.arrived || metres === null ? null
    : metres >= 1000 ? t('journey.remainingKm', { distance: (metres / 1000).toFixed(1) })
      : t('journey.remaining', { distance: metres });

  return (
    <View style={styles.live} testID="journey-live-card">
      {/* Time left and the way to stop, side by side. */}
      <View style={styles.row}>
        <View style={styles.flex} accessibilityLiveRegion="polite">
          <View style={styles.row}>
            <Text variant="titleMedium" style={styles.big}>
              {journey.arrived
                ? t('journey.arrived')
                : journey.remainingSeconds === null
                  ? t('journey.locating')
                  : t('journey.remainingTime', { minutes: minutes(journey.remainingSeconds) })}
            </Text>
            <View style={styles.liveBadge}>
              <View style={styles.liveDot} />
              <Text variant="labelSmall" style={styles.liveBadgeText}>{t('journey.liveBadge')}</Text>
            </View>
          </View>
          {distance ? <Text variant="bodySmall" style={styles.onNavy}>{distance}</Text> : null}
        </View>
        <Button mode="outlined" compact icon="stop-circle-outline" textColor={palette.onNavy} style={styles.endButton}
          labelStyle={styles.buttonLabel} onPress={() => { void journey.stop(); }}>
          {t('journey.stop')}
        </Button>
      </View>

      {/* The point of travelling with the app open: say it while it matters. */}
      {journey.insideAreas.length > 0 ? (
        <View style={styles.warning} accessibilityRole="alert">
          <Icon source="alert-outline" size={20} color={palette.coralDeep} />
          <View style={styles.flex}>
            <Text variant="labelLarge" style={styles.navyText}>{t('journey.inAreaTitle')}</Text>
            <Text variant="bodySmall" style={styles.text}>
              {journey.insideAreas[0].areaName
                ? t('journey.inAreaNamed', { area: journey.insideAreas[0].areaName })
                : t('journey.inArea')}
            </Text>
          </View>
        </View>
      ) : null}

      {journey.shareProblem === 'failed' ? (
        <Text variant="bodySmall" style={styles.errorOnNavy}>{t('journey.shareFailed')}</Text>
      ) : null}
      {journey.shareProblem === 'needs-backend' ? (
        <Text variant="bodySmall" style={styles.onNavyMuted}>{t('journey.shareNeedsBackend')}</Text>
      ) : null}

      {share ? (
        <View style={styles.sharing} testID="sharing-on">
          <View style={styles.row}>
            <Icon source="access-point" size={18} color={palette.mintDeep} />
            <Text variant="labelLarge" style={styles.navyText}>{t('journey.sharingOn')}</Text>
          </View>
          <Text variant="bodySmall" style={styles.text}>{t('journey.sharingUntil', { time: clock(share.expiresAt) })}</Text>
          {contact ? (
            <Button mode="contained" compact icon="message-text-outline" buttonColor={palette.navy}
              textColor={palette.onNavy} labelStyle={styles.buttonLabel} onPress={() => { void sendToContact(share); }}>
              {t('journey.sendTo', { name: contact.name })}
            </Button>
          ) : <Text variant="bodySmall" style={styles.muted}>{t('journey.noContact')}</Text>}
          <View style={styles.buttonRow}>
            <Button mode="text" compact icon="share-variant" textColor={palette.navy} labelStyle={styles.buttonLabel}
              onPress={() => { void shareElsewhere(share); }}>
              {t('journey.shareOther')}
            </Button>
            <Button mode="text" compact icon="access-point-off" textColor={palette.navy} labelStyle={styles.buttonLabel}
              onPress={() => { void journey.stopSharing(); }}>
              {t('journey.stopSharing')}
            </Button>
          </View>
        </View>
      ) : (
        <Button mode="contained" icon="account-heart-outline" loading={journey.sharing}
          buttonColor={palette.mintLight} textColor={palette.navy} labelStyle={styles.buttonLabel}
          disabled={journey.sharing} onPress={() => { void startSharing(); }}>
          {contact ? t('journey.sendTo', { name: contact.name }) : t('journey.share')}
        </Button>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  muted: { color: palette.muted },
  text: { color: palette.text },
  navyText: { color: palette.navy, fontWeight: '700' },
  errorOnNavy: { color: '#FFD7DB' },
  flex: { flex: 1 },
  row: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  buttonRow: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between' },
  // Docked under the screen's content, so it is always in reach while travelling.
  live: {
    backgroundColor: palette.navy, borderTopLeftRadius: tokens.radii.lg, borderTopRightRadius: tokens.radii.lg,
    paddingHorizontal: tokens.spacing.md, paddingVertical: 11, gap: 8, ...tokens.shadows.lift,
  },
  liveBadge: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 8, paddingVertical: 2,
    borderRadius: tokens.radii.pill, backgroundColor: 'rgba(255,255,255,0.14)',
  },
  liveDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: palette.mint },
  liveBadgeText: { color: palette.onNavy, fontWeight: '700' },
  onNavy: { color: palette.onNavy },
  onNavyMuted: { color: palette.onNavyMuted },
  big: { color: palette.onNavy, fontWeight: '800' },
  warning: {
    flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'flex-start', padding: tokens.spacing.sm,
    borderRadius: tokens.radii.md, backgroundColor: palette.coralSoft,
  },
  sharing: {
    gap: 4, paddingHorizontal: tokens.spacing.sm, paddingVertical: 8, borderRadius: tokens.radii.md,
    backgroundColor: palette.mintSoft,
  },
  endButton: { borderColor: 'rgba(255,255,255,0.5)' },
  buttonLabel: { fontSize: 13, marginVertical: 7 },
});
