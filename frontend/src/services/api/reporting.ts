import { z } from 'zod';

import { env } from '../../config/env';
import {
  consentChangeRequestSchema,
  consentChangeResponseSchema,
  countryConsentNoticesSchema,
  createReportRequestSchema,
  followupAnswerRequestSchema,
  followupAnswerResponseSchema,
  followupStateSchema,
  getReportResponseSchema,
  prepareReportRequestSchema,
  preparationResponseSchema,
  reportGuidanceResponseSchema,
  reportReceiptSchema,
  reportHistoryRequestSchema,
  reportHistoryResponseSchema,
  tapDetailsRequestSchema,
  tapDetailsResponseSchema,
  transcribeResponseSchema,
  TRANSCRIPTION_MAX_SECONDS,
  type ConsentChangeRequest,
  type ConsentChangeResponse,
  type ConsentNoticeLocale,
  type CreateReportRequest,
  type FollowupAnswerRequest,
  type FollowupAnswerResponse,
  type FollowupState,
  type PreparationResponse,
  type PrepareReportRequest,
  type ReportReceipt,
  type ReportHistoryRequest,
  type ReportHistoryResponse,
  type ReportGuidanceResponse,
  type TapDetailsRequest,
  type TapDetailsResponse,
  type TranscribeResponse,
  type VoiceLanguage,
} from '../contracts/reporting';
import { ApiError, normalizeApiError } from './ApiError';
import { createApiClient, type ApiRequestDiagnostic } from './client';
import { authenticatedRequest, getSupabaseAccessToken } from '../auth/accessToken';

const uuidSchema = z.string().regex(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);
const countryCodeSchema = z.string().regex(/^[a-z]{2}$/);
const noticeVersionSchema = z.string().min(1).max(64);
const reportIdError = 'A valid report identifier is required.';
const idempotencyKeyError = 'A valid idempotency key is required.';
const PREPARE_TIMEOUT_MS = 35_000;
const CREATE_TIMEOUT_MS = 30_000;
const TRANSCRIBE_TIMEOUT_MS = 30_000;
export const TRANSCRIPTION_MAX_BYTES = 10_000_000;

function logGuidanceRequest(diagnostic: ApiRequestDiagnostic): void {
  if (__DEV__) {
    console.info('[ReportGuidance API]', {
      url: diagnostic.url,
      authorizationAttached: diagnostic.authorizationAttached,
      status: diagnostic.status,
      failure: diagnostic.failure,
    });
  }
}

export async function listReports(request: ReportHistoryRequest, signal?: AbortSignal,
  expectedUserId?: string): Promise<ReportHistoryResponse> {
  const body = parseRequest(reportHistoryRequestSchema, request, 'Check the history page request.');
  return authenticatedRequest('/reports/history', reportHistoryResponseSchema, {
    method: 'POST', json: body, signal, expectedUserId,
  });
}

const countryConsentConfigSchema = z.object({
  reporting: z.object({
    consent_notices: countryConsentNoticesSchema,
  }),
});

function assertUuid(value: string, message: string): string {
  if (!uuidSchema.safeParse(value).success) throw new ApiError('validation', message);
  return value;
}

function parseRequest<T>(schema: z.ZodType<T>, request: unknown, message: string): T {
  const parsed = schema.safeParse(request);
  if (!parsed.success) throw new ApiError('validation', message);
  return parsed.data;
}

function idempotencyHeaders(key: string): HeadersInit {
  return { 'Idempotency-Key': assertUuid(key, idempotencyKeyError) };
}

/**
 * Uploads one in-memory recording once. The audio is never written to disk or retried; the
 * caller wipes the buffer afterwards. The returned transcript is unredacted and must be shown
 * to the reporter for review before it is prepared.
 */
export async function transcribeVoice(
  pcm: ArrayBuffer,
  sampleRateHz: number,
  voiceLanguage: VoiceLanguage,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<TranscribeResponse> {
  if (!Number.isInteger(sampleRateHz) || sampleRateHz < 8000 || sampleRateHz > 48000
    || !['si', 'ta', 'en'].includes(voiceLanguage)) {
    throw new ApiError('validation', 'The recording format is not supported.');
  }
  if (pcm.byteLength === 0 || pcm.byteLength % 2 !== 0) {
    throw new ApiError('validation', 'The recording is empty or incomplete.');
  }
  if (pcm.byteLength > TRANSCRIPTION_MAX_BYTES || pcm.byteLength > TRANSCRIPTION_MAX_SECONDS * sampleRateHz * 2) {
    throw new ApiError('payload-too-large', 'The recording is too long.');
  }
  return authenticatedRequest('/reports/transcribe', transcribeResponseSchema, {
    method: 'POST',
    body: pcm,
    headers: {
      'Content-Type': 'application/octet-stream',
      'X-Sample-Rate-Hz': String(sampleRateHz),
      'X-Voice-Language': voiceLanguage,
    },
    signal,
    timeoutMs: TRANSCRIBE_TIMEOUT_MS,
    expectedUserId,
  });
}

export async function prepareReport(
  request: PrepareReportRequest,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<PreparationResponse> {
  const body = parseRequest(prepareReportRequestSchema, request, 'Check the report preparation details.');
  return authenticatedRequest('/reports/prepare', preparationResponseSchema, {
    method: 'POST',
    json: body,
    signal,
    timeoutMs: PREPARE_TIMEOUT_MS,
    expectedUserId,
  });
}

export async function createReport(
  request: CreateReportRequest,
  idempotencyKey: string,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<ReportReceipt> {
  const body = parseRequest(createReportRequestSchema, request, 'Check the report details before submitting.');
  const headers = idempotencyHeaders(idempotencyKey);
  const accessToken = await getSupabaseAccessToken(expectedUserId);
  try {
    return await createApiClient(env.apiBaseUrl).request('/reports', getReportResponseSchema, {
      method: 'POST',
      json: body,
      headers,
      signal,
      timeoutMs: CREATE_TIMEOUT_MS,
      accessToken,
    });
  } catch (error) {
    const apiError = normalizeApiError(error);
    if (apiError.kind === 'network' || apiError.kind === 'timeout' || apiError.kind === 'invalid-response') {
      throw new ApiError(apiError.kind, 'The report submission could not be confirmed.', apiError.status,
        apiError.reportError, apiError.retryAfterSeconds, true);
    }
    throw apiError;
  }
}

export async function getReport(reportId: string, signal?: AbortSignal, expectedUserId?: string): Promise<ReportReceipt> {
  const id = assertUuid(reportId, reportIdError);
  return authenticatedRequest(`/reports/${id}`, getReportResponseSchema, { signal, expectedUserId });
}

export async function getReportGuidance(
  reportId: string,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<ReportGuidanceResponse> {
  const id = assertUuid(reportId, reportIdError);
  return authenticatedRequest(`/reports/${id}/guidance`, reportGuidanceResponseSchema, {
    signal,
    expectedUserId,
    onDiagnostic: logGuidanceRequest,
  });
}

export async function withdrawReport(
  reportId: string,
  idempotencyKey: string,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<ReportReceipt> {
  const id = assertUuid(reportId, reportIdError);
  return authenticatedRequest(`/reports/${id}/withdraw`, reportReceiptSchema, {
    method: 'POST',
    json: {},
    headers: idempotencyHeaders(idempotencyKey),
    signal,
    expectedUserId,
  });
}

export async function deleteReport(
  reportId: string,
  idempotencyKey: string,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<void> {
  const id = assertUuid(reportId, reportIdError);
  return authenticatedRequest(`/reports/${id}`, z.void(), {
    method: 'DELETE',
    headers: idempotencyHeaders(idempotencyKey),
    signal,
    expectedUserId,
  });
}

export async function updateConsent(
  reportId: string,
  request: ConsentChangeRequest,
  idempotencyKey: string,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<ConsentChangeResponse> {
  const id = assertUuid(reportId, reportIdError);
  const body = parseRequest(consentChangeRequestSchema, request, 'Check the consent selection.');
  return authenticatedRequest(`/reports/${id}/consent`, consentChangeResponseSchema, {
    method: 'PATCH',
    json: body,
    headers: idempotencyHeaders(idempotencyKey),
    signal,
    expectedUserId,
  });
}

export async function addTapDetails(
  reportId: string,
  request: TapDetailsRequest,
  idempotencyKey: string,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<TapDetailsResponse> {
  const id = assertUuid(reportId, reportIdError);
  const body = parseRequest(tapDetailsRequestSchema, request, 'Choose at least one report detail.');
  return authenticatedRequest(`/reports/${id}/details`, tapDetailsResponseSchema, {
    method: 'POST',
    json: body,
    headers: idempotencyHeaders(idempotencyKey),
    signal,
    expectedUserId,
  });
}

export async function getReportFollowups(
  reportId: string,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<FollowupState> {
  const id = assertUuid(reportId, reportIdError);
  return authenticatedRequest(`/reports/${id}/followups`, followupStateSchema, { signal, expectedUserId });
}

export async function answerReportFollowups(
  reportId: string,
  request: FollowupAnswerRequest,
  idempotencyKey: string,
  signal?: AbortSignal,
  expectedUserId?: string,
): Promise<FollowupAnswerResponse> {
  const id = assertUuid(reportId, reportIdError);
  const body = parseRequest(followupAnswerRequestSchema, request, 'Choose an answer or skip these questions.');
  return authenticatedRequest(`/reports/${id}/followups/answers`, followupAnswerResponseSchema, {
    method: 'POST',
    json: body,
    headers: idempotencyHeaders(idempotencyKey),
    signal,
    expectedUserId,
  });
}

export async function getConsentNotice(
  countryCode: string,
  version: string,
  locale: 'en' | 'si' | 'ta',
  signal?: AbortSignal,
): Promise<ConsentNoticeLocale> {
  if (!countryCodeSchema.safeParse(countryCode).success || !noticeVersionSchema.safeParse(version).success) {
    throw new ApiError('validation', 'A valid country and consent notice version are required.');
  }
  const config = await createApiClient(env.apiBaseUrl).request(
    `/config/country/${countryCode}`,
    countryConsentConfigSchema,
    { signal },
  );
  const notice = config.reporting.consent_notices[version]?.[locale];
  if (!notice) throw new ApiError('invalid-response', 'The requested consent notice is unavailable.');
  return notice;
}
