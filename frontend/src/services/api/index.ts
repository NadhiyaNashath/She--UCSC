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
import { getSupabaseAccessToken } from '../auth/accessToken';
import { ApiError } from './ApiError';
import { createApiClient } from './client';
import { apiContacts } from './contacts';
import { apiJourneys } from './journeys';
import { submitApiReport } from './reports';
import {
  addTapDetails as addTapDetailsRequest,
  answerReportFollowups as answerReportFollowupsRequest,
  getReportFollowups as getReportFollowupsRequest,
  createReport as createReportRequest,
  deleteReport as deleteReportRequest,
  getConsentNotice as getConsentNoticeRequest,
  getReport as getReportRequest,
  listReports as listReportsRequest,
  prepareReport as prepareReportRequest,
  transcribeVoice as transcribeVoiceRequest,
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


function apiResult<T>(request: Promise<T>): Promise<ReportingServiceResult<T>> {
  return request.then((data) => ({ mode: 'api', data }));
}

export const apiServices: Omit<AppServices, 'auth'> = {
  reports: {
    listReports(request, context) {
      return apiResult(listReportsRequest(request, context?.signal, context?.userId));
    },
    submitReport: submitApiReport,
    transcribeVoice({ pcm, sampleRateHz, voiceLanguage }, context) {
      return apiResult(transcribeVoiceRequest(pcm, sampleRateHz, voiceLanguage, context?.signal, context?.userId));
    },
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
    getReportFollowups(reportId, context) {
      return apiResult(getReportFollowupsRequest(reportId, context?.signal, context?.userId));
    },
    answerReportFollowups(reportId, request, idempotencyKey, context) {
      return apiResult(answerReportFollowupsRequest(reportId, request, idempotencyKey, context?.signal, context?.userId));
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
      // Route advice is written only for a signed-in traveller. Without a session
      // the routes themselves are still compared.
      const accessToken = await getSupabaseAccessToken().catch(() => undefined);
      return client.request('/journeys/routes', routeComparisonResultSchema, {
        method: 'POST',
        ...(accessToken === undefined ? {} : { accessToken, credentials: 'omit', redirect: 'error' }),
        json: {
          from: toWireCoordinate(request.origin),
          to: toWireCoordinate(request.destination),
          mode: request.travelMode,
          time_period: request.timePeriod,
          ...(request.extraTime === undefined ? {} : { extra_time: request.extraTime }),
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
