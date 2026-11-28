import type { AppServices, HotspotsRequest, ReportingServiceResult } from '../contracts';
import { z } from 'zod';

import { placeSearchResultSchema } from '../contracts/places';
import {
  hotspotsResultSchema,
  journeyConfigSchema,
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
import {
  addTapDetails as addTapDetailsRequest,
  createReport as createReportRequest,
  deleteReport as deleteReportRequest,
  getConsentNotice as getConsentNoticeRequest,
  getReport as getReportRequest,
  listReports as listReportsRequest,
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

function apiResult<T>(request: Promise<T>): Promise<ReportingServiceResult<T>> {
  return request.then((data) => ({ mode: 'api', data }));
}

export const apiServices: Omit<AppServices, 'auth'> = {
  reports: {
    listReports(request, context) {
      return apiResult(listReportsRequest(request, context?.signal, context?.userId));
    },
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
    async getJourneyConfig() {
      return client.request('/journeys/config', journeyConfigSchema);
    },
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
          // EXTRA TIME LIMIT (removed for now):
          // ...(request.maxExtraMinutes === undefined ? {} : { max_extra_minutes: request.maxExtraMinutes }),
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
