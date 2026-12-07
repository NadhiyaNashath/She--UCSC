import {
  Accuracy,
  getCurrentPositionAsync,
  requestForegroundPermissionsAsync,
  watchPositionAsync,
  type LocationObject,
  type LocationSubscription,
} from 'expo-location';
import { activateKeepAwakeAsync, deactivateKeepAwake } from 'expo-keep-awake';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Vibration } from 'react-native';

import { services } from '../../../services';
import { ApiError } from '../../../services/api/ApiError';
import type {
  Coordinate,
  Hotspot,
  JourneySession,
  Route,
  ShareSession,
  TravelMode,
} from '../../../services/contracts';
import { useAuth } from '../../account/authContext';
import { journeyMemory, type JourneySnapshot } from '../storage/journeyMemory';
import { closestOnRoute, haversineM } from '../utils/approach';
import { useApproachWarnings } from './useApproachWarnings';

export { haversineM };

export interface JourneyDestination {
  label: string;
  coordinate: Coordinate;
}

export type LiveJourneyStatus = 'idle' | 'starting' | 'locating' | 'following' | 'denied' | 'unavailable';
// unreachable: an arrival answer did not get through. stop-failed: the link may
// still be on.
export type ShareProblem = 'failed' | 'needs-backend' | 'unreachable' | 'stop-failed' | null;
// What following needs of a route; also what is remembered on the phone.
type FollowedRoute = Pick<Route, 'id' | 'geometry' | 'durationSeconds' | 'distanceMeters'>
  & Partial<Pick<Route, 'role' | 'hotspotsPassed'>>;
// asking: at the destination, waiting for her answer. kept: she chose to keep
// sharing. unanswered: an hour passed, so sharing ended without confirmation.
export type ArrivalState = 'none' | 'asking' | 'kept' | 'confirmed' | 'unanswered';

// Asked again if there is no answer; the same hour after which the link stops.
export const ARRIVAL_REMINDER_MS = 3 * 60_000;
export const ARRIVAL_TIMEOUT_MS = 60 * 60_000;
const KEEP_AWAKE_TAG = 'safestep-journey';

// Arrival ends the sharing, so it takes being close and knowing it: the same
// distance and accuracy the server asks for.
const ARRIVAL_RADIUS_M = 30;
const MAX_ARRIVAL_ACCURACY_M = 30;
// The server hears the position at most this often, and only while sharing:
// following is smooth on the phone; the contact does not need every GPS tick,
// and a slower rate is less location data leaving the device.
const SHARE_INTERVAL_MS = 10_000;
// Well inside the two minutes after which the contact is told it is old.
const HEARTBEAT_MS = 60_000;

const isLive = (share: ShareSession) => Date.parse(share.expiresAt) > Date.now();

export function hasArrived(position: Coordinate, accuracyMeters: number | null, destination: Coordinate): boolean {
  return (accuracyMeters === null || accuracyMeters <= MAX_ARRIVAL_ACCURACY_M)
    && haversineM(position, destination) <= ARRIVAL_RADIUS_M;
}

// Distance left along the route, measured from the closest place on it. That
// place is usually partway along a stretch, so a long straight road counts down
// as it is travelled instead of jumping from corner to corner.
export function remainingAlong(route: Pick<Route, 'geometry'>, position: Coordinate): number {
  const points = route.geometry;
  const spot = closestOnRoute(points, position);
  if (!spot) return 0;
  const { stretch, share } = spot;
  let total = haversineM(points[stretch], points[stretch + 1]) * (1 - share);
  for (let i = stretch + 1; i < points.length - 1; i += 1) total += haversineM(points[i], points[i + 1]);
  return total;
}

/**
 * Follows the traveller along the chosen route, and optionally shares it with
 * an emergency contact through one tokenised link.
 *
 * Following happens entirely on the phone: nothing is sent. The journey is
 * saved on the server only when sharing starts, and deleted when sharing or the
 * journey ends. At the destination she is asked to confirm; sharing never ends
 * on a guess. The journey in progress is remembered on the phone, so it can be
 * resumed or stopped after the app was closed.
 *
 * Reported areas are mentioned as they come up, before she is in one. With
 * watch() there is no route or destination: "ahead" is the way she is moving.
 */
export function useLiveJourney(route: Route | null, destination: JourneyDestination | null,
  travelMode: TravelMode, areas: Hotspot[]) {
  const { user } = useAuth();
  const [status, setStatus] = useState<LiveJourneyStatus>('idle');
  const [position, setPosition] = useState<Coordinate | null>(null);
  const [accuracyMeters, setAccuracy] = useState<number | null>(null);
  // When the latest position was taken, for the expected arrival time.
  const [fixedAt, setFixedAt] = useState<number | null>(null);
  const [active, setActive] = useState(false);
  const [share, setShare] = useState<ShareSession | null>(null);
  const [sharing, setSharing] = useState(false);
  const [shareProblem, setShareProblem] = useState<ShareProblem>(null);
  // When the server last took a position: proof that the contact is being updated.
  const [sentAt, setSentAt] = useState<number | null>(null);
  // The server says she is well past the expected arrival: her contact's page
  // now suggests calling her.
  const [overdue, setOverdue] = useState(false);
  const [arrival, setArrivalState] = useState<ArrivalState>('none');
  // After confirming: until when the contact sees that she arrived.
  const [arrivalSharedUntil, setArrivalSharedUntil] = useState<string | null>(null);
  // A journey found on the phone after the app was closed, not yet resumed.
  const [interrupted, setInterrupted] = useState<JourneySnapshot | null>(null);
  // Frozen at start: picking another route mid-journey changes neither the
  // distance left nor what the contact sees.
  const [activeRoute, setActiveRoute] = useState<FollowedRoute | null>(null);
  const [activeDestination, setActiveDestination] = useState<JourneyDestination | null>(null);
  const [activeMode, setActiveMode] = useState<TravelMode>(travelMode);
  // Watching around her: following with no route or destination.
  const [watching, setWatching] = useState(false);

  const lastSent = useRef(0);
  const following = useRef(false);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  // The GPS callback outlives renders, so it reads these through refs.
  const shareRef = useRef<ShareSession | null>(null);
  const savedRef = useRef<JourneySession | null>(null);
  const targetRef = useRef<JourneyDestination | null>(null);
  const arrivalRef = useRef<ArrivalState>('none');
  const startedAt = useRef(0);
  const userRef = useRef(user);
  useEffect(() => { userRef.current = user; }, [user]);

  const setArrival = useCallback((next: ArrivalState) => {
    arrivalRef.current = next;
    setArrivalState(next);
  }, []);

  const clearTimers = useCallback(() => {
    timers.current.forEach(clearTimeout);
    timers.current = [];
  }, []);

  const forgetShare = useCallback(() => {
    savedRef.current = null;
    shareRef.current = null;
    setShare(null);
    setSentAt(null);
    setOverdue(false);
  }, []);

  const applyExpiry = useCallback((expiresAt: string) => {
    const current = shareRef.current;
    if (!current || current.expiresAt === expiresAt) return;
    shareRef.current = { ...current, expiresAt };
    setShare(shareRef.current);
  }, []);

  // At the destination: buzz and ask. While shared, remind after a few minutes
  // and, an hour on, stop sharing without claiming an arrival.
  const askArrival = useCallback(() => {
    if (arrivalRef.current !== 'none') return;
    setArrival('asking');
    Vibration.vibrate();
    clearTimers();
    timers.current = [
      setTimeout(() => { if (arrivalRef.current === 'asking') Vibration.vibrate(); }, ARRIVAL_REMINDER_MS),
      setTimeout(() => {
        const current = shareRef.current;
        const owner = userRef.current;
        if (arrivalRef.current !== 'asking' || !current || !owner) return;
        // The server ends the link too; this covers one that never heard.
        void services.journeys.stopSharing(current.id, { userId: owner.id }).catch(() => undefined);
        forgetShare();
        setArrival('unanswered');
      }, ARRIVAL_TIMEOUT_MS),
    ];
  }, [clearTimers, forgetShare, setArrival]);

  const send = useCallback((next: Coordinate, accuracy: number | null, force = false) => {
    const saved = savedRef.current;
    const owner = userRef.current;
    if (!saved || !owner || !shareRef.current) return;
    // Arrival is sent at once, so the contact hears of it without delay.
    const arriving = arrivalRef.current === 'none' && targetRef.current !== null
      && hasArrived(next, accuracy, targetRef.current.coordinate);
    const now = Date.now();
    if (!force && !arriving && now - lastSent.current < SHARE_INTERVAL_MS) return;
    lastSent.current = now;
    services.journeys.updateLocation(saved.id, next, accuracy, { userId: owner.id },
      arrivalRef.current !== 'kept')
      .then((session) => {
        if (savedRef.current?.id !== saved.id) return;
        setShareProblem(null);
        // The link expired or was stopped elsewhere.
        if (!session.sharing) { forgetShare(); return; }
        setSentAt(Date.now());
        setOverdue(session.overdue === true && session.status === 'active');
        // Arriving shortens the link; show the time the server holds.
        if (session.shareExpiresAt) applyExpiry(session.shareExpiresAt);
        if (session.status === 'arrived') askArrival();
      })
      .catch(() => { if (savedRef.current?.id === saved.id) setShareProblem('failed'); });
  }, [applyExpiry, askArrival, forgetShare]);

  const handleFix = useCallback((fix: LocationObject) => {
    if (!following.current) return;
    const next = { latitude: fix.coords.latitude, longitude: fix.coords.longitude };
    const accuracy = fix.coords.accuracy ?? null;
    setPosition(next);
    setAccuracy(accuracy);
    setFixedAt(Date.now());
    setStatus('following');
    if (targetRef.current && hasArrived(next, accuracy, targetRef.current.coordinate)) askArrival();
    send(next, accuracy);
  }, [askArrival, send]);

  // Follows the position for as long as a journey is on. Tied to the journey
  // rather than started by hand, so a screen that is rebuilt (or reloaded while
  // developing) starts following again instead of leaving the dot frozen.
  useEffect(() => {
    if (!active) return undefined;
    let ended = false;
    let subscription: LocationSubscription | null = null;
    void watchPositionAsync(
      // Every few steps, so the dot visibly moves on foot.
      { accuracy: Accuracy.High, timeInterval: 3_000, distanceInterval: 3 }, handleFix)
      .then((created) => { if (ended) created.remove(); else subscription = created; })
      .catch(() => { if (!ended) setStatus('unavailable'); });
    return () => { ended = true; subscription?.remove(); };
  }, [active, handleFix]);

  // Location permission, asked or confirmed before any watching starts.
  const permitted = useCallback(async () => {
    try {
      const permission = await requestForegroundPermissionsAsync();
      if (permission.granted) return true;
      setStatus('denied');
    } catch { setStatus('unavailable'); }
    return false;
  }, []);

  const begin = useCallback((nextRoute: FollowedRoute, nextDestination: JourneyDestination,
    mode: TravelMode) => {
    following.current = true;
    targetRef.current = nextDestination;
    setWatching(false);
    setActive(true);
    setActiveRoute(nextRoute);
    setActiveDestination(nextDestination);
    setActiveMode(mode);
    setStatus('locating');
  }, []);

  // Removes the saved journey, its link and the shared position from the server.
  // False when the server could not be reached, so the link may still be live.
  const deleteSaved = useCallback(async (journeyId: string) => {
    const owner = userRef.current;
    if (!owner) return true;
    try {
      await services.journeys.stop(journeyId, { userId: owner.id });
      return true;
    } catch (error) {
      return error instanceof ApiError && error.kind === 'not-found';
    }
  }, []);

  const start = useCallback(async () => {
    if (!route || !destination) return;
    setStatus('starting');
    setShareProblem(null);
    setArrivalSharedUntil(null);
    setArrival('none');
    if (!(await permitted())) return;
    // A new journey replaces an interrupted one, including its link.
    if (interrupted?.share) void deleteSaved(interrupted.share.journeyId);
    setInterrupted(null);
    startedAt.current = Date.now();
    begin(route, destination, travelMode);
  }, [begin, deleteSaved, destination, interrupted, permitted, route, setArrival, travelMode]);

  // "Watch around me": no plan needed. Nothing is saved or sent; there is no
  // destination to arrive at, and nothing to share.
  const watch = useCallback(async () => {
    if (following.current) return;
    setStatus('starting');
    setShareProblem(null);
    setArrival('none');
    if (!(await permitted())) return;
    following.current = true;
    targetRef.current = null;
    startedAt.current = Date.now();
    setWatching(true);
    setActive(true);
    setActiveRoute(null);
    setActiveDestination(null);
    setActiveMode(travelMode);
    setStatus('locating');
  }, [permitted, setArrival, travelMode]);

  const stop = useCallback(async () => {
    // The shared journey is removed first: if that fails she must know her
    // contact's link is still on, so nothing is cleared.
    const journeyId = savedRef.current?.id
      ?? interrupted?.share?.journeyId ?? null;
    if (journeyId && !(await deleteSaved(journeyId))) { setShareProblem('stop-failed'); return; }
    clearTimers();
    following.current = false;
    // After a confirmed arrival nothing is left to remove on the server: the
    // position is gone and the notice expires by itself.
    forgetShare();
    setActive(false); setSharing(false); setShareProblem(null); setArrivalSharedUntil(null); setArrival('none');
    setInterrupted(null); setActiveRoute(null); setActiveDestination(null); setWatching(false);
    setPosition(null); setAccuracy(null); setStatus('idle');
    await journeyMemory.clear();
  }, [clearTimers, deleteSaved, forgetShare, interrupted, setArrival]);

  const resume = useCallback(async () => {
    const found = interrupted;
    if (!found || !(await permitted())) return;
    const live = found.share !== null && isLive(found.share);
    savedRef.current = live ? found.saved : null;
    shareRef.current = live ? found.share : null;
    setShare(shareRef.current);
    setShareProblem(null);
    startedAt.current = found.startedAt;
    // "Keep sharing" is remembered; an unanswered question is asked again.
    setArrival(found.arrival === 'kept' ? 'kept' : 'none');
    setInterrupted(null);
    begin(found.route, found.destination, found.travelMode);
  }, [begin, interrupted, permitted, setArrival]);

  // Look for a journey the app was closed on.
  useEffect(() => {
    let current = true;
    void journeyMemory.load().then((found) => {
      if (!current || following.current) return;
      // Someone else's journey is not offered to whoever signs in next.
      if (!found || found.userId !== (user?.id ?? null)) { setInterrupted(null); return; }
      // A link that has run out is dropped quietly: only the journey is offered.
      setInterrupted(found.share && !isLive(found.share) ? { ...found, share: null, saved: null } : found);
    });
    return () => { current = false; };
  }, [user?.id]);

  // Nor may an interrupted journey's card go on offering a link that ran out.
  const interruptedExpiresAt = interrupted?.share?.expiresAt;
  useEffect(() => {
    if (!interruptedExpiresAt) return undefined;
    const timer = setTimeout(() => {
      setInterrupted((found) => (found ? { ...found, share: null, saved: null } : found));
    }, Math.max(0, Date.parse(interruptedExpiresAt) - Date.now()));
    return () => clearTimeout(timer);
  }, [interruptedExpiresAt]);

  // Remember the journey as it changes.
  useEffect(() => {
    if (!active || !activeRoute || !activeDestination) return;
    // A confirmed arrival leaves nothing to come back to.
    if (arrival === 'confirmed') { void journeyMemory.clear(); return; }
    void journeyMemory.save({
      version: 1, userId: user?.id ?? null, startedAt: startedAt.current, travelMode: activeMode,
      route: {
        id: activeRoute.id, geometry: activeRoute.geometry,
        durationSeconds: activeRoute.durationSeconds, distanceMeters: activeRoute.distanceMeters,
        role: activeRoute.role, hotspotsPassed: activeRoute.hotspotsPassed,
      },
      destination: activeDestination, saved: share ? savedRef.current : null, share, arrival,
    });
  }, [active, activeDestination, activeMode, activeRoute, arrival, share, user?.id]);

  // During a journey the screen stays on: a locked phone neither sends her
  // position nor tells her about an area coming up.
  useEffect(() => {
    if (!active) return undefined;
    void activateKeepAwakeAsync(KEEP_AWAKE_TAG).catch(() => undefined);
    return () => { void Promise.resolve(deactivateKeepAwake(KEEP_AWAKE_TAG)).catch(() => undefined); };
  }, [active]);
  const shareId = share?.id;

  // Standing still produces no GPS ticks, so a fresh fix is taken now and then:
  // otherwise the contact would be told the position is old.
  useEffect(() => {
    if (!shareId) return undefined;
    const beat = setInterval(() => {
      if (Date.now() - lastSent.current < HEARTBEAT_MS) return;
      void Promise.resolve(getCurrentPositionAsync({ accuracy: Accuracy.High }))
        .then(handleFix).catch(() => undefined);
    }, HEARTBEAT_MS / 2);
    return () => clearInterval(beat);
  }, [handleFix, shareId]);

  // The card must not say "sharing" once the link has run out.
  const shareExpiresAt = share?.expiresAt;
  useEffect(() => {
    if (!shareExpiresAt) return undefined;
    const timer = setTimeout(() => {
      forgetShare();
      if (arrivalRef.current === 'asking') setArrival('unanswered');
    }, Math.max(0, Date.parse(shareExpiresAt) - Date.now()));
    return () => clearTimeout(timer);
  }, [forgetShare, setArrival, shareExpiresAt]);

  const startSharing = useCallback(async (): Promise<ShareSession | null> => {
    if (!following.current || !activeRoute || !activeDestination) return null;
    if (!user) { setShareProblem('failed'); return null; }
    setSharing(true);
    setShareProblem(null);
    const journeyStamp = startedAt.current;
    let saved: JourneySession | null = null;
    try {
      saved = await services.journeys.start({
        routeId: activeRoute.id, travelMode: activeMode, destination: activeDestination.coordinate,
        destinationLabel: activeDestination.label, geometry: activeRoute.geometry,
        etaMinutes: activeRoute.durationSeconds / 60,
      }, { userId: user.id });
      const created = await services.journeys.share(saved.id, { userId: user.id });
      // Ended while the link was being made: leave nothing behind.
      if (!following.current || startedAt.current !== journeyStamp) { await deleteSaved(saved.id); return null; }
      savedRef.current = saved;
      shareRef.current = created;
      setShare(created);
      setArrivalSharedUntil(null);
      // Sharing from the destination asks again, now that there is a contact.
      if (arrivalRef.current !== 'kept') setArrival('none');
      // The contact should see a dot straight away, not after the next tick.
      if (position) send(position, accuracyMeters, true);
      return created;
    } catch (error) {
      if (saved) await deleteSaved(saved.id);
      setShareProblem(error instanceof ApiError && error.kind === 'not-implemented' ? 'needs-backend' : 'failed');
      return null;
    } finally { setSharing(false); }
  }, [accuracyMeters, activeDestination, activeMode, activeRoute, deleteSaved, position, send, setArrival, user]);

  const stopSharing = useCallback(async () => {
    const current = shareRef.current ?? interrupted?.share ?? null;
    if (!current || !user) return;
    try {
      await services.journeys.stopSharing(current.id, { userId: user.id });
    } catch (error) {
      if (!(error instanceof ApiError && error.kind === 'not-found')) { setShareProblem('stop-failed'); return; }
    }
    forgetShare();
    clearTimers();
    setShareProblem(null);
    if (arrivalRef.current === 'asking') setArrival('none');
    if (interrupted) {
      const unshared = { ...interrupted, share: null, saved: null };
      setInterrupted(unshared);
      await journeyMemory.save(unshared);
    }
  }, [clearTimers, forgetShare, interrupted, setArrival, user]);

  // "Yes, I've arrived": tell the contact and stop; with no one watching, end.
  const confirmArrival = useCallback(async () => {
    const saved = savedRef.current;
    if (!saved || !shareRef.current || !user) { await stop(); return; }
    try {
      const session = await services.journeys.confirmArrival(saved.id, true, { userId: user.id });
      clearTimers();
      setShareProblem(null);
      setArrivalSharedUntil(session.shareExpiresAt);
      setArrival('confirmed');
      forgetShare();
    } catch { setShareProblem('unreachable'); }
  }, [clearTimers, forgetShare, setArrival, stop, user]);

  // The question stays up until the server has heard the answer.
  const keepSharing = useCallback(async () => {
    const saved = savedRef.current;
    if (!saved || !user) return;
    try {
      const session = await services.journeys.confirmArrival(saved.id, false, { userId: user.id });
      clearTimers();
      setShareProblem(null);
      setArrival('kept');
      if (session.shareExpiresAt) applyExpiry(session.shareExpiresAt);
    } catch { setShareProblem('unreachable'); }
  }, [applyExpiry, clearTimers, setArrival, user]);

  // No reminder may fire after the screen is gone.
  useEffect(() => () => clearTimers(), [clearTimers]);

  const followed: FollowedRoute | null = watching ? null : activeRoute ?? route;
  const target = watching ? null : activeDestination ?? destination;
  const approach = useApproachWarnings({
    active, position, accuracyMeters, travelMode: activeMode, areas,
    routePoints: active && !watching ? activeRoute?.geometry ?? null : null,
  });
  const remainingMeters = followed && position ? remainingAlong(followed, position) : null;
  const totalMeters = followed ? Math.max(1, followed.distanceMeters) : 1;
  const remainingSeconds = remainingMeters === null || !followed
    ? null
    : Math.round(followed.durationSeconds * Math.min(1, remainingMeters / totalMeters));
  const arrived = arrival === 'confirmed'
    || (position !== null && target !== null && hasArrived(position, accuracyMeters, target.coordinate));

  return {
    status,
    active,
    arrival,
    arrivalSharedUntil,
    interrupted,
    watching,
    watch,
    resume,
    confirmArrival,
    keepSharing,
    // The line being followed, for the map when no comparison is on screen.
    path: active ? activeRoute?.geometry ?? null : null,
    routeId: activeRoute?.id ?? null,
    // What was chosen, as shown on its card when the journey started.
    followedRoute: activeRoute,
    destinationLabel: target?.label ?? '',
    position,
    accuracyMeters,
    remainingMeters,
    remainingSeconds,
    arrivalAt: fixedAt === null || remainingSeconds === null ? null : fixedAt + remainingSeconds * 1000,
    // How far along the followed route, from 0 to 1.
    progress: remainingMeters === null ? 0 : Math.min(1, Math.max(0, 1 - remainingMeters / totalMeters)),
    arrived,
    // Named rather than counted: "you are in a reported area" is the useful sentence.
    insideAreas: position ? areas.filter((area) => haversineM(position, area.center) <= area.radiusM) : [],
    // Areas coming up, nearest first, each with the distance to its edge.
    approaching: approach.ahead,
    dismissApproach: approach.dismiss,
    share,
    sharing,
    shareProblem,
    sentAt,
    overdue,
    start,
    stop,
    startSharing,
    stopSharing,
  };
}

export type LiveJourney = ReturnType<typeof useLiveJourney>;
