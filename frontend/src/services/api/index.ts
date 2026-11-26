import type { AppServices, HotspotsRequest } from '../contracts';

import { placeSearchResultSchema } from '../contracts/places';
import {
  hotspotsResultSchema,
  routeAdviceSchema,
  routeComparisonResultSchema,
  toWireCoordinate,
} from '../contracts/safetyMap';
import { env } from '../../config/env';
import { ApiError } from './ApiError';
import { createApiClient } from './client';
import { apiContacts } from './contacts';
import { apiJourneys } from './journeys';
import { submitApiReport } from './reports';

const client = createApiClient(env.apiBaseUrl);

// The backend takes min_lng,min_lat,max_lng,max_lat; the app works in
// { latitude, longitude } throughout. The swap happens here, once.
function bboxParam({ bounds }: HotspotsRequest) {
  if (!bounds) return null;
  return [
    bounds.southWest.longitude,
    bounds.southWest.latitude,
    bounds.northEast.longitude,
    bounds.northEast.latitude,
  ].join(',');
}

// No endpoint or authentication contract exists yet for these. Do not guess either.
const notAgreed = (what: string) => async (): Promise<never> => {
  throw new ApiError('not-implemented', `The backend ${what} contract has not been agreed.`);
};

export const apiServices: Omit<AppServices, 'auth'> = {
  reports: {
    submitReport: submitApiReport,
    transcribeVoice: notAgreed('transcription'),
  },
  contacts: apiContacts,
  status: {
    async getStatus() {
      throw new ApiError('not-implemented', 'The backend status contract has not been agreed.');
    },
  },
  // Geocoding is proxied by the backend, so the provider stays off the device.
  places: {
    async searchPlaces({ query, limit = 6, lang = 'en' }) {
      const trimmed = query.trim();
      // Fewer than two characters cannot return a useful match; do not ask.
      if (trimmed.length < 2) return [];
      const result = await client.request('/journeys/search-places', placeSearchResultSchema, {
        method: 'POST', json: { query: trimmed.slice(0, 200), limit, lang },
      });
      return result.places;
    },
  },
  safetyMap: {
    async getHotspots(request) {
      const query = new URLSearchParams({ time_period: request.timePeriod });
      const bbox = bboxParam(request);
      if (bbox) query.set('bbox', bbox);
      if (request.windowDays) query.set('window_days', String(request.windowDays));
      return client.request(`/hotspots?${query}`, hotspotsResultSchema);
    },
    async compareRoutes(request) {
      return client.request('/journeys/routes', routeComparisonResultSchema, {
        method: 'POST',
        json: {
          from: toWireCoordinate(request.origin),
          to: toWireCoordinate(request.destination),
          mode: request.travelMode,
          time_period: request.timePeriod,
          ...(request.maxExtraMinutes === undefined ? {} : { max_extra_minutes: request.maxExtraMinutes }),
          ...(request.language === undefined ? {} : { language: request.language }),
        },
      });
    },
    async getRouteAdvice(caseId) {
      return client.request(`/journeys/routes/${encodeURIComponent(caseId)}/advice`, routeAdviceSchema);
    },
  },
  journeys: apiJourneys,
};
