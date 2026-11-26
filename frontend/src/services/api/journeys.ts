import { z } from 'zod';

import { authenticatedRequest } from '../auth/accessToken';
import type { JourneyService } from '../contracts';
import { journeySessionSchema, shareSessionSchema, shareStopSchema } from '../contracts/journeys';
import { toWireCoordinate } from '../contracts/safetyMap';

// Signed-in only. Positions are sent only while a share is live (the hook
// enforces it, and the server stores nothing otherwise). Never cached.
const options = { credentials: 'omit', cache: 'no-store', redirect: 'error' } as const;
const id = (value: string) => encodeURIComponent(value);

export const apiJourneys: JourneyService = {
  start(request, { userId }) {
    return authenticatedRequest('/journeys/start', journeySessionSchema, {
      ...options, expectedUserId: userId, method: 'POST',
      json: {
        route_id: request.routeId,
        mode: request.travelMode,
        destination: toWireCoordinate(request.destination),
        destination_label: request.destinationLabel.slice(0, 80),
        // The server caps geometry at 2000 points; a planned route is far below.
        geometry: request.geometry.slice(0, 2000).map(toWireCoordinate),
        eta_minutes: Math.max(0, Math.min(1440, request.etaMinutes)),
      },
    });
  },
  updateLocation(journeyId, position, accuracyMeters, { userId }) {
    return authenticatedRequest(`/journeys/${id(journeyId)}/location`, journeySessionSchema, {
      ...options, expectedUserId: userId, method: 'POST',
      json: { location: toWireCoordinate(position), accuracy_m: accuracyMeters },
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
