import { z } from 'zod';

import { authenticatedRequest } from '../auth/accessToken';
import type { JourneyService } from '../contracts';
import { journeySessionSchema, shareSessionSchema, shareStopSchema } from '../contracts/journeys';
import { toWireCoordinate } from '../contracts/safetyMap';

// Signed-in only. Positions are sent only while a share is live (the hook
// enforces it, and the server stores nothing otherwise). Never cached.
const options = { credentials: 'omit', cache: 'no-store', redirect: 'error' } as const;
const id = (value: string) => encodeURIComponent(value);

export const MAX_GEOMETRY_POINTS = 2000;

// Keeps at most `limit` points, evenly spread, always including both ends.
export function thinPath<T>(points: T[], limit: number): T[] {
  if (points.length <= limit) return points;
  const step = (points.length - 1) / (limit - 1);
  return Array.from({ length: limit }, (_, index) => points[Math.round(index * step)]);
}

export const apiJourneys: JourneyService = {
  start(request, { userId }) {
    return authenticatedRequest('/journeys/start', journeySessionSchema, {
      ...options, expectedUserId: userId, method: 'POST',
      json: {
        route_id: request.routeId,
        mode: request.travelMode,
        destination: toWireCoordinate(request.destination),
        destination_label: request.destinationLabel.slice(0, 80),
        // The server caps geometry at 2000 points. A long drive has more, so
        // the line is thinned evenly: cutting it off would lose the destination.
        geometry: thinPath(request.geometry, MAX_GEOMETRY_POINTS).map(toWireCoordinate),
        eta_minutes: Math.max(0, Math.min(1440, request.etaMinutes)),
      },
    });
  },
  updateLocation(journeyId, position, accuracyMeters, { userId }, detectArrival = true) {
    return authenticatedRequest(`/journeys/${id(journeyId)}/location`, journeySessionSchema, {
      ...options, expectedUserId: userId, method: 'POST',
      json: { location: toWireCoordinate(position), accuracy_m: accuracyMeters, detect_arrival: detectArrival },
    });
  },
  confirmArrival(journeyId, confirmed, { userId }) {
    return authenticatedRequest(`/journeys/${id(journeyId)}/arrival`, journeySessionSchema, {
      ...options, expectedUserId: userId, method: 'POST', json: { confirmed },
    });
  },
  stop(journeyId, { userId }) {
    return authenticatedRequest(`/journeys/${id(journeyId)}/stop`, journeySessionSchema, {
      ...options, expectedUserId: userId, method: 'POST',
    });
  },
  share(journeyId, { userId }) {
    return authenticatedRequest('/share-sessions', shareSessionSchema, {
      ...options, expectedUserId: userId, method: 'POST', json: { journey_id: journeyId },
    });
  },
  async stopSharing(shareId, { userId }) {
    await authenticatedRequest(`/share-sessions/${id(shareId)}/stop`, shareStopSchema.or(z.unknown()), {
      ...options, expectedUserId: userId, method: 'POST',
    });
  },
};
