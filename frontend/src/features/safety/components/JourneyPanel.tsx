import { useTranslation } from 'react-i18next';
import { Share, StyleSheet, View } from 'react-native';
import { Button, Icon, Text } from 'react-native-paper';

import type { EmergencyContact, ShareSession } from '../../../services/contracts';
import { SectionCard } from '../../../shared/components/SectionCard';
import { tokens } from '../../../shared/theme/tokens';
import { openSmsDraft } from '../../emergency/sms';
import type { LiveJourney } from '../hooks/useLiveJourney';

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
      <SectionCard title={t('journey.title')} subtitle={t('journey.subtitle')} icon="navigation-variant-outline"
        testID="journey-card">
        {journey.status === 'denied' ? <Text variant="bodyMedium" style={styles.muted}>{t('journey.locationDenied')}</Text> : null}
        {journey.status === 'unavailable' ? <Text variant="bodyMedium" style={styles.muted}>{t('journey.locationUnavailable')}</Text> : null}
        {journey.status === 'failed' ? <Text variant="bodyMedium" style={styles.error}>{t('journey.startFailed')}</Text> : null}
        <Button mode="contained" icon="navigation-variant" disabled={!canStart}
          loading={journey.status === 'starting'} onPress={() => { void journey.start(); }}>
          {t('journey.start')}
        </Button>
        {!canStart ? <Text variant="bodySmall" style={styles.muted}>{t('journey.chooseRouteFirst')}</Text> : null}
        <Text variant="bodySmall" style={styles.muted}>{t('journey.privacyNote')}</Text>
      </SectionCard>
    );
  }

  const { share } = journey;
  return (
    <SectionCard title={journey.arrived ? t('journey.arrivedLabel') : t('journey.walkingLabel')}
      icon="navigation-variant" collapsible={false} testID="journey-live-card">
      <View style={styles.headline} accessibilityLiveRegion="polite">
        <Text variant="headlineSmall" style={styles.big}>
          {journey.arrived
            ? t('journey.arrived')
            : journey.remainingSeconds === null
              ? t('journey.locating')
              : t('journey.remainingTime', { minutes: minutes(journey.remainingSeconds) })}
        </Text>
        {!journey.arrived && journey.remainingMeters !== null ? (
          <Text variant="bodyMedium" style={styles.muted}>
            {t('journey.remaining', { distance: Math.round(journey.remainingMeters) })}
          </Text>
        ) : null}
      </View>

      {/* The point of travelling with the app open: say it while it matters. */}
      {journey.insideAreas.length > 0 ? (
        <View style={styles.warning} accessibilityRole="alert">
          <Icon source="alert-outline" size={20} color={tokens.colors.coralDeep} />
          <View style={styles.flex}>
            <Text variant="labelLarge">{t('journey.inAreaTitle')}</Text>
            <Text variant="bodyMedium" style={styles.muted}>
              {journey.insideAreas[0].areaName
                ? t('journey.inAreaNamed', { area: journey.insideAreas[0].areaName })
                : t('journey.inArea')}
            </Text>
          </View>
        </View>
      ) : null}

      {journey.shareProblem === 'failed' ? <Text variant="bodyMedium" style={styles.error}>{t('journey.shareFailed')}</Text> : null}
      {journey.shareProblem === 'needs-backend' ? <Text variant="bodyMedium" style={styles.muted}>{t('journey.shareNeedsBackend')}</Text> : null}

      {share ? (
        <View style={styles.sharing} testID="sharing-on">
          <View style={styles.row}>
            <Icon source="access-point" size={20} color={tokens.colors.primaryDark} />
            <Text variant="labelLarge">{t('journey.sharingOn')}</Text>
          </View>
          <Text variant="bodyMedium" style={styles.muted}>{t('journey.sharingUntil', { time: clock(share.expiresAt) })}</Text>
          {contact ? (
            <Button mode="contained-tonal" icon="message-text-outline" onPress={() => { void sendToContact(share); }}>
              {t('journey.sendTo', { name: contact.name })}
            </Button>
          ) : <Text variant="bodySmall" style={styles.muted}>{t('journey.noContact')}</Text>}
          <Button mode="outlined" icon="share-variant" onPress={() => { void shareElsewhere(share); }}>
            {t('journey.shareOther')}
          </Button>
          <Button mode="text" icon="access-point-off" onPress={() => { void journey.stopSharing(); }}>
            {t('journey.stopSharing')}
          </Button>
          <Text variant="bodySmall" style={styles.muted}>{t('journey.shareExpiry')}</Text>
        </View>
      ) : (
        <Button mode="contained-tonal" icon="account-heart-outline" loading={journey.sharing}
          disabled={journey.sharing} onPress={() => { void startSharing(); }}>
          {contact ? t('journey.sendTo', { name: contact.name }) : t('journey.share')}
        </Button>
      )}

      <Button mode="outlined" icon="stop-circle-outline" onPress={() => { void journey.stop(); }}>
        {t('journey.stop')}
      </Button>
      <Text variant="bodySmall" style={styles.muted}>{t('journey.privacyNote')}</Text>
    </SectionCard>
  );
}

const styles = StyleSheet.create({
  headline: { gap: tokens.spacing.xs },
  big: { color: tokens.colors.primaryDark, fontWeight: '700' },
  muted: { color: tokens.colors.textSecondary },
  error: { color: tokens.colors.status.error },
  warning: {
    flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'flex-start', padding: tokens.spacing.md,
    borderRadius: tokens.radii.sm, backgroundColor: '#FFF3D6',
  },
  flex: { flex: 1, gap: tokens.spacing.xs },
  sharing: {
    gap: tokens.spacing.sm, padding: tokens.spacing.md, borderRadius: tokens.radii.sm,
    backgroundColor: tokens.colors.homeGradientStart,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
});
