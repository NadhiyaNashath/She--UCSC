import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Share, StyleSheet, View } from 'react-native';
import { ActivityIndicator, Button, Icon, IconButton, Text, TouchableRipple } from 'react-native-paper';

import type { EmergencyContact, ShareSession } from '../../../services/contracts';
import { tokens } from '../../../shared/theme/tokens';
import { openSmsDraft } from '../../emergency/sms';
import { dockShadow, palette } from '../constants/palette';
import type { LiveJourney } from '../hooks/useLiveJourney';
import { JourneyTrack } from './JourneyTrack';
import { LiveAvatar } from './LiveAvatar';

// The live journey, once started (the start button itself floats on the map).
interface JourneyPanelProps {
  journey: LiveJourney;
  destinationLabel: string;
  // The primary emergency contact (first in the list), if there is one.
  contact: EmergencyContact | null;
  // The drag handle, when there is something to drag up.
  handle?: ReactNode;
  // Plan again from here, when an area is coming up on the route.
  onReroute?: () => void;
}

function minutes(seconds: number) {
  return Math.max(1, Math.round(seconds / 60));
}

export function JourneyPanel({ journey, destinationLabel, contact, handle = null, onReroute }: JourneyPanelProps) {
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
  // Sharing starts, then the link goes out the way that was pressed.
  const startSharing = async (send: (share: ShareSession) => Promise<void>) => {
    const created = await journey.startSharing();
    if (created) await send(created);
  };
  const shareAction = contact ? t('journey.sendTo', { name: contact.name }) : t('journey.share');
  // With no contact to text, the share sheet is the only way the link can go.
  const sendFirst = contact ? sendToContact : shareElsewhere;
  const unreachable = journey.shareProblem === 'unreachable' || journey.shareProblem === 'stop-failed' ? (
    <Text variant="bodySmall" style={styles.error} accessibilityRole="alert">
      {t(journey.shareProblem === 'stop-failed' ? 'journey.stopFailed' : 'journey.unreachable')}
    </Text>
  ) : null;

  // The app was closed mid-journey: offer to carry on, or to end it all.
  const found = journey.interrupted;
  if (!journey.active && found) {
    return (
      <View style={styles.live} testID="journey-interrupted">
        <View style={styles.hero}>
          <Text variant="titleMedium" style={styles.big} accessibilityRole="header">
            {t('journey.interruptedTitle', { destination: found.destination.label || t('planner.end') })}
          </Text>
          <Text variant="bodySmall" style={styles.text}>
            {found.share
              ? t('journey.interruptedSharing', { time: clock(found.share.expiresAt) })
              : t('journey.interruptedPrivate')}
          </Text>
        </View>
        {journey.status === 'denied' ? (
          <Text variant="bodySmall" style={styles.error}>{t('journey.locationDenied')}</Text>
        ) : null}
        {unreachable}
        <Button mode="contained" icon="play" buttonColor={palette.mint} textColor={palette.navy}
          onPress={() => { void journey.resume(); }}>
          {t('journey.resume')}
        </Button>
        <View style={styles.row}>
          {found.share ? (
            <Button mode="contained-tonal" compact buttonColor={palette.navySoft} textColor={palette.navy} style={styles.flex}
              onPress={() => { void journey.stopSharing(); }}>
              {t('journey.stopSharing')}
            </Button>
          ) : null}
          <Button mode="contained-tonal" compact buttonColor={palette.coralSoft} textColor={palette.navy} style={styles.flex}
            onPress={() => { void journey.stop(); }}>
            {t('journey.stop')}
          </Button>
        </View>
      </View>
    );
  }

  const { share, followedRoute: followed, watching } = journey;
  // The nearest area coming up, rounded: "about 250 m" is what can be known.
  const coming = journey.approaching[0] ?? null;
  const ahead = (meters: number) => (meters >= 1000
    ? t('journey.aheadDistanceKm', { distance: (meters / 1000).toFixed(1) })
    : t('journey.aheadDistance', { distance: Math.max(10, Math.round(meters / 10) * 10) }));
  // Metres up close; from a kilometre on, kilometres to one decimal.
  const metres = journey.remainingMeters === null ? null : Math.round(journey.remainingMeters);
  const distance = journey.arrived || metres === null ? null
    : metres >= 1000 ? t('journey.remainingKm', { distance: (metres / 1000).toFixed(1) })
      : t('journey.remaining', { distance: metres });

  return (
    <View style={styles.live} testID="journey-live-card">
      {handle}
      {/* The journey at a glance: time left, the road, and the way to stop. */}
      <View style={styles.hero}>
        {/* Live and the way to stop on top; the time left gets the full width. */}
        <View style={styles.heroTop}>
          <View style={styles.liveBadge}>
            <View style={styles.liveDot} />
            <Text variant="labelSmall" style={styles.liveBadgeText}>{t('journey.liveBadge')}</Text>
          </View>
          <Button mode="contained-tonal" compact icon="stop-circle-outline" buttonColor={palette.surface}
            textColor={palette.navy} labelStyle={styles.buttonLabel} onPress={() => { void journey.stop(); }}>
            {t(watching ? 'journey.watchStop' : 'journey.stop')}
          </Button>
        </View>
        {watching ? (
          <View testID="watching">
            <Text variant="titleSmall" style={styles.big}>{t('journey.watchTitle')}</Text>
            <Text variant="bodySmall" style={styles.text}>
              {journey.position === null ? t('journey.locating') : t('journey.watchHint')}
            </Text>
          </View>
        ) : (
          <>
            <Text variant="titleSmall" style={styles.big} numberOfLines={1} adjustsFontSizeToFit
              accessibilityLiveRegion="polite">
              {journey.arrived
                ? t('journey.arrived')
                : journey.remainingSeconds === null
                  ? t('journey.locating')
                  // Time and distance left, on one line.
                  : [t('journey.remainingTime', { minutes: minutes(journey.remainingSeconds) }), distance]
                    .filter(Boolean).join(' · ')}
            </Text>
            <JourneyTrack progress={journey.arrived ? 1 : journey.progress} label={t('journey.progress')} />
            {/* Each of these stays whole: if both do not fit, the second moves down. */}
            <View style={styles.underRoad}>
              {/* The route being followed. Its length is the distance above. */}
              {followed?.role ? (
                <Text variant="bodySmall" style={styles.muted} testID="followed-route">
                  {[
                    t(`routes.role.${followed.role}`),
                    ...(followed.hotspotsPassed === undefined || followed.role === 'avoids-all' ? []
                      : [t('routes.hotspotsPassed', { count: followed.hotspotsPassed })]),
                  ].join(' · ')}
                </Text>
              ) : null}
              {journey.arrived || journey.arrivalAt === null ? null : (
                <Text variant="bodySmall" style={styles.arriveAt}>
                  {t('journey.arriveAbout', { time: clock(new Date(journey.arrivalAt).toISOString()) })}
                </Text>
              )}
            </View>
          </>
        )}

        {/* Before she is in it: the nearest area coming up, and what she can do. */}
        {coming ? (
          <View style={styles.warning} accessibilityRole="alert" testID="approach-warning">
            <Icon source="map-marker-alert-outline" size={20} color={palette.coralDeep} />
            <View style={[styles.flex, styles.warningBody]}>
              <Text variant="labelLarge" style={styles.navyText}>
                {[t('journey.aheadTitle'), ahead(coming.metersAhead)].join(' · ')}
              </Text>
              <Text variant="bodySmall" style={styles.text}>
                {coming.area.areaName
                  ? t('journey.aheadNamed', { area: coming.area.areaName })
                  : t('journey.ahead')}
              </Text>
              <View style={styles.actions}>
                {/* Planning again ends this journey, so not while a contact is following it. */}
                {onReroute && !watching && !share ? (
                  <Button mode="contained" compact icon="directions-fork" buttonColor={palette.mint}
                    textColor={palette.navy} labelStyle={styles.buttonLabel} onPress={onReroute}>
                    {t('journey.aheadReroute')}
                  </Button>
                ) : null}
                {!watching && !share ? (
                  <Button mode="contained-tonal" compact icon="send" buttonColor={palette.surface}
                    textColor={palette.navy} labelStyle={styles.buttonLabel} disabled={journey.sharing}
                    onPress={() => { void startSharing(sendFirst); }}>
                    {t('journey.aheadShare')}
                  </Button>
                ) : null}
                <Button mode="text" compact textColor={palette.navy} labelStyle={styles.buttonLabel}
                  onPress={() => journey.dismissApproach(coming.area.id)}>
                  {t('journey.aheadDismiss')}
                </Button>
              </View>
            </View>
          </View>
        ) : null}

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

        {/* From the server: past the expected arrival, so her contact is told to call. */}
        {share && journey.overdue ? (
          <View style={styles.warning} accessibilityRole="alert" testID="journey-overdue">
            <Icon source="clock-alert-outline" size={20} color={palette.coralDeep} />
            <Text variant="bodySmall" style={[styles.text, styles.flex]}>{t('journey.overdue')}</Text>
          </View>
        ) : null}

        {journey.shareProblem === 'failed' ? (
          <Text variant="bodySmall" style={styles.error}>{t('journey.shareFailed')}</Text>
        ) : null}
        {journey.shareProblem === 'needs-backend' ? (
          <Text variant="bodySmall" style={styles.muted}>{t('journey.shareNeedsBackend')}</Text>
        ) : null}
        {unreachable}

        {/* Arriving is asked about, never assumed. */}
        {journey.arrival === 'asking' ? (
          <View style={styles.prompt} testID="arrival-prompt" accessibilityRole="alert">
            <Text variant="titleSmall" style={styles.navyText}>
              {t(share ? 'journey.arrivedAsk' : 'journey.arrivedTitle')}
            </Text>
            <View style={styles.row}>
              <Button mode="contained" compact buttonColor={palette.mint} textColor={palette.navy} style={styles.flex}
                onPress={() => { void journey.confirmArrival(); }}>
                {t(share ? 'journey.arrivedYes' : 'journey.stop')}
              </Button>
              {share ? (
                <Button mode="text" compact textColor={palette.navy} onPress={() => { void journey.keepSharing(); }}>
                  {t('journey.keepSharing')}
                </Button>
              ) : null}
            </View>
          </View>
        ) : null}

        {/* Watching has no destination and nothing to share. */}
        {watching ? null : journey.arrival === 'confirmed' && journey.arrivalSharedUntil ? (
          <Text variant="bodySmall" style={styles.text}>
            {t('journey.contactSeesArrived', { time: clock(journey.arrivalSharedUntil) })}
          </Text>
        ) : journey.arrival === 'unanswered' ? (
          <Text variant="bodySmall" style={styles.text}>{t('journey.arrivalUnanswered')}</Text>
        ) : share ? (
          <View style={styles.sharing} testID="sharing-on">
            <View style={styles.row}>
              <LiveAvatar contact={contact} live />
              <View style={styles.flex}>
                <Text variant="labelLarge" style={styles.navyText}>{t('journey.sharingOn')}</Text>
                {/* Until when, and the one thing she must do for it to work. */}
                <Text variant="bodySmall" style={styles.text}>
                  {t('journey.sharingShort', { time: clock(share.expiresAt) })}
                </Text>
                {/* Real news from the server, not a promise. */}
                <View style={styles.sent} testID="position-sent" accessibilityLiveRegion="polite">
                  <Icon source={journey.sentAt === null ? 'dots-horizontal' : 'check-circle'} size={13}
                    color={journey.sentAt === null ? palette.muted : palette.mintDeep} />
                  <Text variant="bodySmall" style={styles.muted}>
                    {journey.sentAt === null ? t('journey.sendingPosition')
                      : t('journey.positionSent', { time: clock(new Date(journey.sentAt).toISOString()) })}
                  </Text>
                </View>
              </View>
            </View>
            {contact ? null : (
              <Text variant="bodySmall" style={styles.error}>{t('journey.shareNoContact')}</Text>
            )}
            {/* The link goes only when she sends it: the app cannot know whether she has. */}
            <View style={styles.actions}>
              <Button mode="contained" compact icon={contact ? 'message-text-outline' : 'share-variant'}
                buttonColor={palette.mint} textColor={palette.navy} labelStyle={styles.buttonLabel}
                onPress={() => { void (contact ? sendToContact(share) : shareElsewhere(share)); }}>
                {contact ? t('journey.sendTo', { name: contact.name }) : t('journey.shareLink')}
              </Button>
              {contact ? (
                <IconButton icon="share-variant" size={18} iconColor={palette.navy} containerColor={palette.surface}
                  style={styles.iconAction} accessibilityLabel={t('journey.shareOther')}
                  onPress={() => { void shareElsewhere(share); }} />
              ) : null}
              <View style={styles.flex} />
              <Button mode="text" compact textColor={palette.navy} labelStyle={styles.buttonLabel}
                onPress={() => { void journey.stopSharing(); }}>
                {t('journey.stopSharing')}
              </Button>
            </View>
          </View>
        ) : journey.arrival === 'asking' ? null : (
          <View style={[styles.person, journey.sharing && styles.disabled]}>
            <TouchableRipple style={styles.flex}
              onPress={() => { void startSharing(sendFirst); }} disabled={journey.sharing}
              accessibilityRole="button" accessibilityState={{ disabled: journey.sharing, busy: journey.sharing }}
              accessibilityLabel={shareAction}>
              <View style={styles.personRow}>
                <LiveAvatar contact={contact} />
                <View style={styles.flex}>
                  <Text variant="titleSmall" style={styles.personTitle}>{shareAction}</Text>
                  <Text variant="bodySmall" style={styles.personHint}>
                    {t(contact ? 'journey.shareHint' : 'journey.shareHintNoContact')}
                  </Text>
                </View>
                {journey.sharing
                  ? <ActivityIndicator size={20} color={palette.surface} />
                  : <View style={styles.send}><Icon source="send" size={18} color={palette.navy} /></View>}
              </View>
            </TouchableRipple>
            {/* Any other app, from the start. */}
            {contact ? (
              <IconButton icon="share-variant" size={18} iconColor={palette.navy} containerColor={palette.surface}
                style={styles.shareStart} disabled={journey.sharing} accessibilityLabel={t('journey.shareOther')}
                onPress={() => { void startSharing(shareElsewhere); }} />
            ) : null}
          </View>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  muted: { color: palette.muted },
  text: { color: palette.text },
  navyText: { color: palette.navy, fontWeight: '700' },
  error: { color: tokens.colors.status.error },
  flex: { flex: 1 },
  row: { flexDirection: 'row', alignItems: 'center', gap: tokens.spacing.sm },
  actions: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 6 },
  iconAction: { margin: 0, width: 32, height: 32 },
  sent: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  // Docked under the screen's content, so it is always in reach while travelling.
  // Light, and lifted off the content above it by its shadow.
  live: {
    backgroundColor: palette.surface, borderTopLeftRadius: tokens.radii.lg, borderTopRightRadius: tokens.radii.lg,
    paddingHorizontal: tokens.spacing.md, paddingVertical: 8, gap: 6, ...dockShadow,
  },
  // A soft mint panel holds what changes as she travels.
  hero: { gap: 4, paddingHorizontal: 10, paddingVertical: 7, borderRadius: 16, backgroundColor: palette.mintSoft },
  heroTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  underRoad: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', columnGap: 8, rowGap: 2 },
  arriveAt: { color: palette.text, marginLeft: 'auto' },
  liveBadge: {
    flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 8,
    paddingVertical: 2, borderRadius: tokens.radii.pill, backgroundColor: palette.surface,
  },
  // Sharing is the one thing to do once moving: a filled navy bar, hard to miss.
  person: {
    flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 4, paddingLeft: 10, paddingRight: 8,
    borderRadius: tokens.radii.md, backgroundColor: palette.navy,
  },
  personTitle: { color: palette.surface, fontWeight: '700' },
  personHint: { color: palette.surface, opacity: 0.85 },
  // Level with the send circle beside it.
  shareStart: { margin: 0, width: 34, height: 34 },
  personRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10 },
  send: {
    width: 34, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center',
    backgroundColor: palette.coral,
  },
  disabled: { opacity: 0.6 },
  liveDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: palette.coralDeep },
  liveBadgeText: { color: palette.navy, fontWeight: '700' },
  big: { color: palette.navy, fontWeight: '700' },
  warning: {
    flexDirection: 'row', gap: tokens.spacing.sm, alignItems: 'flex-start', padding: tokens.spacing.sm,
    borderRadius: tokens.radii.md, backgroundColor: palette.coralSoft,
  },
  warningBody: { gap: 4 },
  prompt: {
    gap: tokens.spacing.sm, padding: tokens.spacing.sm, borderRadius: tokens.radii.md, backgroundColor: palette.coralSoft,
  },
  sharing: { gap: 4, borderTopWidth: 1, borderTopColor: palette.surface, paddingTop: 8, marginTop: 2 },
  buttonLabel: { fontSize: 13, marginVertical: 5 },
});
