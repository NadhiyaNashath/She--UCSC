import {
  Accuracy,
  requestForegroundPermissionsAsync,
  watchPositionAsync,
  type LocationSubscription,
} from 'expo-location';
import { useCallback, useEffect, useRef, useState } from 'react';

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

export interface JourneyDestination {
  label: string;
  coordinate: Coordinate;
}

export type LiveJourneyStatus = 'idle' | 'starting' | 'locating' | 'following' | 'denied' | 'unavailable' | 'failed';
export type ShareProblem = 'failed' | 'needs-backend' | null;

const EARTH_RADIUS_M = 6_371_000;
const ARRIVAL_RADIUS_M = 75;
// The server hears the position at most this often, and only while sharing:
// following is smooth on the phone; the contact does not need every GPS tick,
// and a slower rate is less location data leaving the device.
const SHARE_INTERVAL_MS = 10_000;

export function haversineM(a: Coordinate, b: Coordinate): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(b.latitude - a.latitude);
  const dLon = toRad(b.longitude - a.longitude);
  const h = Math.sin(dLat / 2) ** 2
    + Math.cos(toRad(a.latitude)) * Math.cos(toRad(b.latitude)) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(h));
}

// Distance left along the route from whichever of its points is nearest, so
// stepping off the route shortens as you rejoin rather than jumping.
export function remainingAlong(route: Route, position: Coordinate): number {
  let nearest = 0;
  let best = Infinity;
  route.geometry.forEach((point, index) => {
    const distance = haversineM(point, position);
    if (distance < best) { best = distance; nearest = index; }
  });
  let total = 0;
  for (let i = nearest; i < route.geometry.length - 1; i += 1) {
    total += haversineM(route.geometry[i], route.geometry[i + 1]);
  }
  return total;
}

/**
 * Follows the traveller along the chosen route, and optionally shares it with
 * an emergency contact through one tokenised link.
 *
 * Position never leaves the phone unless sharing was started explicitly, and
 * stops leaving the moment sharing or the journey ends; ending deletes the
 * shared position on the server rather than hiding it.
 */
export function useLiveJourney(route: Route | null, destination: JourneyDestination | null,
  travelMode: TravelMode, areas: Hotspot[]) {
  const { user } = useAuth();
  const [status, setStatus] = useState<LiveJourneyStatus>('idle');
  const [position, setPosition] = useState<Coordinate | null>(null);
  const [accuracyMeters, setAccuracy] = useState<number | null>(null);
  const [journey, setJourney] = useState<JourneySession | null>(null);
  const [share, setShare] = useState<ShareSession | null>(null);
  const [sharing, setSharing] = useState(false);
  const [shareProblem, setShareProblem] = useState<ShareProblem>(null);
  // Frozen at start: picking another route mid-journey changes neither the
  // distance left nor what the contact sees.
  const [activeRoute, setActiveRoute] = useState<Route | null>(null);
  const [activeDestination, setActiveDestination] = useState<JourneyDestination | null>(null);

  const subscription = useRef<LocationSubscription | null>(null);
  const lastSent = useRef(0);
  const shareRef = useRef<ShareSession | null>(null);
  const journeyRef = useRef<JourneySession | null>(null);
  const userRef = useRef(user);
  // The GPS callback outlives renders, so it reads the latest values via refs.
  useEffect(() => {
    shareRef.current = share;
    journeyRef.current = journey;
    userRef.current = user;
  }, [journey, share, user]);

  const send = useCallback((next: Coordinate, accuracy: number | null, force = false) => {
    const current = journeyRef.current;
    const owner = userRef.current;
    if (!current || !owner || !shareRef.current) return;
    const now = Date.now();
    if (!force && now - lastSent.current < SHARE_INTERVAL_MS) return;
    lastSent.current = now;
    services.journeys.updateLocation(current.id, next, accuracy, { userId: owner.id })
      .then((session) => { setJourney(session); if (!session.sharing) setShare(null); })
      .catch(() => { setShareProblem('failed'); });
  }, []);

  const stopWatching = useCallback(() => {
    subscription.current?.remove();
    subscription.current = null;
  }, []);

  const start = useCallback(async () => {
    if (!route || !destination || !user) return;
    setStatus('starting');
    setShareProblem(null);
    try {
      const permission = await requestForegroundPermissionsAsync();
      if (!permission.granted) { setStatus('denied'); return; }
    } catch { setStatus('unavailable'); return; }

    let session: JourneySession;
    try {
      session = await services.journeys.start({
        routeId: route.id, travelMode, destination: destination.coordinate,
        destinationLabel: destination.label, geometry: route.geometry,
        etaMinutes: route.durationSeconds / 60,
      }, { userId: user.id });
    } catch { setStatus('failed'); return; }
    setJourney(session);
    journeyRef.current = session;
    setActiveRoute(route);
    setActiveDestination(destination);
    setStatus('locating');

    try {
      subscription.current = await watchPositionAsync(
        { accuracy: Accuracy.High, timeInterval: 5_000, distanceInterval: 10 },
        (fix) => {
          const next = { latitude: fix.coords.latitude, longitude: fix.coords.longitude };
          const accuracy = fix.coords.accuracy ?? null;
          setPosition(next);
          setAccuracy(accuracy);
          setStatus('following');
          send(next, accuracy);
        },
      );
    } catch { setStatus('unavailable'); }
  }, [destination, route, send, travelMode, user]);

  const stop = useCallback(async () => {
    stopWatching();
    const current = journeyRef.current;
    const owner = userRef.current;
    setJourney(null); setShare(null); setSharing(false); setShareProblem(null);
    setActiveRoute(null); setActiveDestination(null);
    setPosition(null); setAccuracy(null); setStatus('idle');
    // Ending removes the share and its position on the server now.
    if (current && owner) await services.journeys.stop(current.id, { userId: owner.id }).catch(() => undefined);
  }, [stopWatching]);

  const startSharing = useCallback(async (): Promise<ShareSession | null> => {
    const current = journeyRef.current;
    if (!current || !user) return null;
    setSharing(true);
    setShareProblem(null);
    try {
      const created = await services.journeys.share(current.id, { userId: user.id });
      setShare(created);
      shareRef.current = created;
      // The contact should see a dot straight away, not after the next tick.
      if (position) send(position, accuracyMeters, true);
      return created;
    } catch (error) {
      setShareProblem(error instanceof ApiError && error.kind === 'not-implemented' ? 'needs-backend' : 'failed');
      return null;
    } finally { setSharing(false); }
  }, [accuracyMeters, position, send, user]);

  const stopSharing = useCallback(async () => {
    const current = shareRef.current;
    setShare(null);
    if (current && user) await services.journeys.stopSharing(current.id, { userId: user.id }).catch(() => undefined);
  }, [user]);

  // A journey must not keep watching after the screen is gone.
  useEffect(() => stopWatching, [stopWatching]);

  const followed = activeRoute ?? route;
  const target = activeDestination ?? destination;
  const remainingMeters = followed && position ? remainingAlong(followed, position) : null;
  const totalMeters = followed ? Math.max(1, followed.distanceMeters) : 1;
  const remainingSeconds = remainingMeters === null || !followed
    ? null
    : Math.round(followed.durationSeconds * Math.min(1, remainingMeters / totalMeters));
  const arrived = journey?.status === 'arrived'
    || (position !== null && target !== null && haversineM(position, target.coordinate) <= ARRIVAL_RADIUS_M);

  return {
    status,
    active: journey !== null,
    routeId: activeRoute?.id ?? null,
    destinationLabel: target?.label ?? '',
    position,
    accuracyMeters,
    remainingMeters,
    remainingSeconds,
    arrived,
    // Named rather than counted: "you are in a reported area" is the useful sentence.
    insideAreas: position ? areas.filter((area) => haversineM(position, area.center) <= area.radiusM) : [],
    share,
    sharing,
    shareProblem,
    start,
    stop,
    startSharing,
    stopSharing,
  };
}

export type LiveJourney = ReturnType<typeof useLiveJourney>;
