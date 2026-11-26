import { useTranslation } from 'react-i18next';
import { Share, StyleSheet, View } from 'react-native';
import { Button, Icon, Text } from 'react-native-paper';

import type { EmergencyContact, ShareSession } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { openSmsDraft } from '../../emergency/sms';
import { palette } from '../constants/palette';
import type { LiveJourney } from '../hooks/useLiveJourney';
import { InfoRow, Panel } from './SafetyUi';

interface JourneyPanelProps {
  journey: LiveJourney;
  canStart: boolean;
  destinationLabel: string;
  // The primary emergency contact (first in the list), if there is one.
  contact: EmergencyContact | null;
}

function minutes(seconds: number) {
  return Math.max(1, Math.round(seconds / 60));
}

export function JourneyPanel({ journey, canStart, destinationLabel, contact }: JourneyPanelProps) {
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

  if (!journey.active) {
    return (
      <Panel title={t('journey.title')} subtitle={t('journey.subtitle')} icon="navigation-variant-outline"
        iconTone="mint" testID="journey-card">
        {journey.status === 'denied' ? <InfoRow icon="map-marker-off-outline" text={t('journey.locationDenied')} /> : null}
        {journey.status === 'unavailable' ? <InfoRow icon="crosshairs-question" text={t('journey.locationUnavailable')} /> : null}
        {journey.status === 'failed' ? (
          <Text variant="bodyMedium" style={styles.error}>{t('journey.startFailed')}</Text>
        ) : null}
        <Button mode="contained" icon="navigation-variant" disabled={!canStart}
          buttonColor={palette.navy} textColor={palette.onNavy} contentStyle={styles.bigButton}
          labelStyle={styles.bigLabel}
          loading={journey.status === 'starting'} onPress={() => { void journey.start(); }}>
          {t('journey.start')}
        </Button>
        {!canStart ? <Text variant="bodySmall" style={styles.muted}>{t('journey.chooseRouteFirst')}</Text> : null}
        <InfoRow icon="lock-outline" text={t('journey.privacyNote')} />
      </Panel>
    );
  }

  const { share } = journey;
  return (
    <View style={styles.live} testID="journey-live-card">
      <View style={styles.liveHeader}>
        <View style={styles.liveBadge}>
          <View style={styles.liveDot} />
          <Text variant="labelMedium" style={styles.liveBadgeText}>{t('journey.liveBadge')}</Text>
        </View>
        <Text variant="titleMedium" style={styles.liveTitle} accessibilityRole="header">
          {journey.arrived ? t('journey.arrivedLabel') : t('journey.walkingLabel')}
        </Text>
      </View>

      {destinationLabel ? (
        <View style={styles.row}>
          <Icon source="map-marker" size={18} color={palette.coral} />
          <Text variant="bodyLarge" style={styles.onNavy} numberOfLines={1}>{destinationLabel}</Text>
        </View>
      ) : null}

      <View style={styles.headline} accessibilityLiveRegion="polite">
        <Text variant="displaySmall" style={styles.big}>
          {journey.arrived
            ? t('journey.arrived')
            : journey.remainingSeconds === null
              ? t('journey.locating')
              : t('journey.remainingTime', { minutes: minutes(journey.remainingSeconds) })}
        </Text>
        {!journey.arrived && journey.remainingMeters !== null ? (
          <Text variant="bodyMedium" style={styles.onNavyMuted}>
            {t('journey.remaining', { distance: Math.round(journey.remainingMeters) })}
          </Text>
        ) : null}
      </View>

      {/* The point of travelling with the app open: say it while it matters. */}
      {journey.insideAreas.length > 0 ? (
        <View style={styles.warning} accessibilityRole="alert">
          <Icon source="alert-outline" size={22} color={palette.coralDeep} />
          <View style={styles.flex}>
            <Text variant="labelLarge" style={styles.navyText}>{t('journey.inAreaTitle')}</Text>
            <Text variant="bodyMedium" style={styles.text}>
              {journey.insideAreas[0].areaName
                ? t('journey.inAreaNamed', { area: journey.insideAreas[0].areaName })
                : t('journey.inArea')}
            </Text>
          </View>
        </View>
      ) : null}

      {journey.shareProblem === 'failed' ? (
        <Text variant="bodyMedium" style={styles.errorOnNavy}>{t('journey.shareFailed')}</Text>
      ) : null}
      {journey.shareProblem === 'needs-backend' ? (
        <Text variant="bodyMedium" style={styles.onNavyMuted}>{t('journey.shareNeedsBackend')}</Text>
      ) : null}

      {share ? (
        <View style={styles.sharing} testID="sharing-on">
          <View style={styles.row}>
            <Icon source="access-point" size={22} color={palette.mintDeep} />
            <Text variant="titleSmall" style={styles.navyText}>{t('journey.sharingOn')}</Text>
          </View>
          <Text variant="bodyMedium" style={styles.text}>{t('journey.sharingUntil', { time: clock(share.expiresAt) })}</Text>
          {contact ? (
            <Button mode="contained" icon="message-text-outline" buttonColor={palette.navy} textColor={palette.onNavy}
              onPress={() => { void sendToContact(share); }}>
              {t('journey.sendTo', { name: contact.name })}
            </Button>
          ) : <Text variant="bodySmall" style={styles.muted}>{t('journey.noContact')}</Text>}
          <View style={styles.buttonRow}>
            <Button mode="outlined" icon="share-variant" textColor={palette.navy} style={styles.flex}
              onPress={() => { void shareElsewhere(share); }}>
              {t('journey.shareOther')}
            </Button>
            <Button mode="text" icon="access-point-off" textColor={palette.navy}
              onPress={() => { void journey.stopSharing(); }}>
              {t('journey.stopSharing')}
            </Button>
          </View>
          <Text variant="bodySmall" style={styles.muted}>{t('journey.shareExpiry')}</Text>
        </View>
      ) : (
        <Button mode="contained" icon="account-heart-outline" loading={journey.sharing}
          buttonColor={palette.mintLight} textColor={palette.navy} contentStyle={styles.bigButton}
          labelStyle={styles.bigLabel}
          disabled={journey.sharing} onPress={() => { void startSharing(); }}>
          {contact ? t('journey.sendTo', { name: contact.name }) : t('journey.share')}
        </Button>
      )}

      <Button mode="outlined" icon="stop-circle-outline" textColor={palette.onNavy} style={styles.endButton}
        onPress={() => { void journey.stop(); }}>
        {t('journey.stop')}
      </Button>
      <View style={styles.row}>
        <Icon source="lock-outline" size={16} color={palette.onNavyMuted} />
        <Text variant="bodySmall" style={[styles.onNavyMuted, styles.flex]}>{t('journey.privacyNote')}</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  bigButton: { height: 52 },
  bigLabel: { fontSize: 16, fontWeight: '700' },
  muted: { color: palette.muted },
  text: { color: palette.text },
  navyText: { color: palette.navy, fontWeight: '700' },
  error: { color: tokens.colors.status.error },
  errorOnNavy: { color: '#FFD7DB' },
  flex: { flex: 1 },
  row: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  buttonRow: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.xs },
  live: {
    backgroundColor: palette.navy, borderRadius: tokens.radii.lg, padding: tokens.spacing.lg,
    gap: tokens.spacing.md, ...tokens.shadows.lift,
  },
  liveHeader: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  liveBadge: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 4,
    borderRadius: tokens.radii.pill, backgroundColor: 'rgba(255,255,255,0.14)',
  },
  liveDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: palette.mint },
  liveBadgeText: { color: palette.onNavy, fontWeight: '700' },
  liveTitle: { color: palette.onNavy, fontWeight: '700', flex: 1 },
  onNavy: { color: palette.onNavy, flex: 1 },
  onNavyMuted: { color: palette.onNavyMuted },
  headline: { gap: 2 },
  big: { color: palette.onNavy, fontWeight: '800' },
  warning: {
    flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'flex-start', padding: tokens.spacing.md,
    borderRadius: tokens.radii.md, backgroundColor: palette.coralSoft,
  },
  sharing: {
    gap: tokens.spacing.sm, padding: tokens.spacing.md, borderRadius: tokens.radii.md, backgroundColor: palette.mintSoft,
  },
  endButton: { borderColor: 'rgba(255,255,255,0.5)' },
});
