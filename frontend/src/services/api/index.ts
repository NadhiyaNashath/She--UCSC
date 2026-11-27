import type { AppServices, HotspotsRequest, ReportingServiceResult } from '../contracts';
import { z } from 'zod';

import { placeSuggestionSchema } from '../contracts/places';
import {
  hotspotsResultSchema,
  routeComparisonResultSchema,
} from '../contracts/safetyMap';
import { env } from '../../config/env';
import { ApiError } from './ApiError';
import { createApiClient } from './client';
import { apiContacts } from './contacts';
import { submitApiReport } from './reports';
import {
  addTapDetails as addTapDetailsRequest,
  createReport as createReportRequest,
  deleteReport as deleteReportRequest,
  getConsentNotice as getConsentNoticeRequest,
  getReport as getReportRequest,
  prepareReport as prepareReportRequest,
  updateConsent as updateConsentRequest,
  withdrawReport as withdrawReportRequest,
} from './reporting';

export {
  addTapDetails,
  createReport,
  deleteReport,
  getConsentNotice,
  getReport,
  prepareReport,
  updateConsent,
  withdrawReport,
} from './reporting';

const client = createApiClient(env.apiBaseUrl);

// The backend takes min_lon,min_lat,max_lon,max_lat; the app works in
// { latitude, longitude } throughout. The swap happens here, once.
function bboxParam({ bounds }: HotspotsRequest) {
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

function apiResult<T>(request: Promise<T>): Promise<ReportingServiceResult<T>> {
  return request.then((data) => ({ mode: 'api', data }));
}

export const apiServices: Omit<AppServices, 'auth'> = {
  reports: {
    submitReport: submitApiReport,
    transcribeVoice: notAgreed('transcription'),
    prepareReport(request, context) {
      return apiResult(prepareReportRequest(request, context?.signal, context?.userId));
    },
    createReport(request, idempotencyKey, context) {
      return apiResult(createReportRequest(request, idempotencyKey, context?.signal, context?.userId));
    },
    getReport(reportId, context) {
      return apiResult(getReportRequest(reportId, context?.signal, context?.userId));
    },
    withdrawReport(reportId, idempotencyKey, context) {
      return apiResult(withdrawReportRequest(reportId, idempotencyKey, context?.signal, context?.userId));
    },
    deleteReport(reportId, idempotencyKey, context) {
      return apiResult(deleteReportRequest(reportId, idempotencyKey, context?.signal, context?.userId));
    },
    updateConsent(reportId, request, idempotencyKey, context) {
      return apiResult(updateConsentRequest(reportId, request, idempotencyKey, context?.signal, context?.userId));
    },
    addTapDetails(reportId, request, idempotencyKey, context) {
      return apiResult(addTapDetailsRequest(reportId, request, idempotencyKey, context?.signal, context?.userId));
    },
    getConsentNotice(countryCode, version, locale, context) {
      return apiResult(getConsentNoticeRequest(countryCode, version, locale, context?.signal));
    },
  },
  contacts: apiContacts,
  status: {
    async getStatus() {
      throw new ApiError('not-implemented', 'The backend status contract has not been agreed.');
    },
  },
  // Geocoding is proxied by the backend, so the provider stays off the device.
  places: {
    async searchPlaces({ query, limit = 6 }) {
      const trimmed = query.trim();
      // The endpoint requires at least two characters; asking anyway would be
      // a guaranteed 422.
      if (trimmed.length < 2) return [];
      const params = new URLSearchParams({ q: trimmed, limit: String(limit) });
      return client.request(
        `/api/v1/safety-map/places?${params}`,
        z.array(placeSuggestionSchema),
      );
    },
  },
  safetyMap: {
    async getHotspots(request) {
      const query = new URLSearchParams({
        bbox: bboxParam(request),
        time_period: request.timePeriod,
      });
      if (request.windowDays) query.set('window_days', String(request.windowDays));
      return client.request(`/api/v1/safety-map/hotspots?${query}`, hotspotsResultSchema);
    },
    async compareRoutes(request) {
      return client.request('/api/v1/safety-map/routes/compare', routeComparisonResultSchema, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          origin: request.origin,
          destination: request.destination,
          time_period: request.timePeriod,
          travel_mode: request.travelMode,
        }),
      });
    },
  },
};
