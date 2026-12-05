import { z } from 'zod';
import type {
  ConsentChangeRequest,
  ConsentChangeResponse,
  ConsentNoticeLocale,
  CreateReportRequest,
  FollowupAnswerRequest,
  FollowupAnswerResponse,
  FollowupState,
  PreparationResponse,
  PrepareReportRequest,
  ReportReceipt as ReportingReceipt,
  ReportHistoryRequest, ReportHistoryResponse,
  TapDetailsRequest,
  TapDetailsResponse,
  TranscribeResponse,
  VoiceLanguage,
} from './reporting';

// Legacy screen form models. New report API operations use contracts/reporting.ts.

export const incidentCategories = [
  'verbal_harassment',
  'following',
  'physical_assault',
  'theft',
  'unsafe_conditions',
  'transport_issue',
  'other',
] as const;
export const incidentCategorySchema = z.enum(incidentCategories);
export type IncidentCategory = z.infer<typeof incidentCategorySchema>;

// `unknown` means "not enough information", never "low".
export const severityLevels = ['low', 'moderate', 'high', 'unknown'] as const;
export type SeverityLevel = (typeof severityLevels)[number];

export const confidenceLevels = ['low', 'medium', 'high'] as const;
export type ConfidenceLevel = (typeof confidenceLevels)[number];

/** @deprecated Legacy screen period; the report contract uses `unknown`. */
export const incidentTimes = ['morning', 'afternoon', 'evening', 'night', 'late_night', 'not_sure'] as const;
/** @deprecated Legacy screen period; the report contract uses `unknown`. */
export type IncidentTime = (typeof incidentTimes)[number];

export const lightingLevels = ['well_lit', 'dim', 'dark', 'unsure'] as const;
/** @deprecated Legacy screen choice; use the tap-details contract enums. */
export type LightingLevel = (typeof lightingLevels)[number];

/** @deprecated Use the reporting wire-contract text bounds. */
export const DESCRIPTION_MIN_LENGTH = 10;
/** @deprecated Use the reporting wire-contract text bounds. */
export const DESCRIPTION_MAX_LENGTH = 1000;

// Explicit { latitude, longitude } at UI boundaries. Always approximate (rounded), never a precise point.
/** @deprecated Legacy screen input; prepare requests use reporting/prepareLocationSchema. */
export const approximateLocationSchema = z.object({
  latitude: z.number().min(-90).max(90),
  longitude: z.number().min(-180).max(180),
  source: z.enum(['device', 'district']),
  districtId: z.string().optional(),
});
/** @deprecated Legacy screen input; prepare requests use reporting location schemas. */
export type ApproximateLocation = z.infer<typeof approximateLocationSchema>;

/** @deprecated Legacy screen input requires a date with a clock; use reporting/reportTimeSchema. */
export const reportTimingSchema = z.object({
  incidentDate: z.string().optional(),
  clockTime: z.string().optional(),
  timePeriod: z.enum(incidentTimes).optional(),
}).superRefine((value, ctx) => {
  const date = value.incidentDate;
  const time = value.clockTime;
  if (date && (!/^\d{4}-\d{2}-\d{2}$/.test(date) || Number(date.slice(0, 4)) < 1 || Number.isNaN(Date.parse(`${date}T00:00:00Z`))
    || new Date(`${date}T00:00:00Z`).toISOString().slice(0, 10) !== date)) {
    ctx.addIssue({ code: 'custom', path: ['incidentDate'], message: 'Enter a valid date (YYYY-MM-DD).' });
  }
  if (time && !/^([01]\d|2[0-3]):[0-5]\d$/.test(time)) {
    ctx.addIssue({ code: 'custom', path: ['clockTime'], message: 'Enter a 24-hour time (HH:mm).' });
  }
  if (date && !time) ctx.addIssue({ code: 'custom', path: ['clockTime'], message: 'A date needs a clock time.' });
  if (time && value.timePeriod) ctx.addIssue({ code: 'custom', path: ['timePeriod'], message: 'Choose a clock time or a time period.' });
});
/** @deprecated Legacy screen form; use the reporting request schemas. */
export const reportSubmissionSchema = reportTimingSchema.safeExtend({
  description: z.string().trim().min(DESCRIPTION_MIN_LENGTH).max(DESCRIPTION_MAX_LENGTH),
  inputMethod: z.enum(['typed', 'voice']),
  location: approximateLocationSchema.optional(),
  lighting: z.enum(lightingLevels).optional(),
});
/** @deprecated Legacy screen input; retained until the reporting screens migrate. */
export type ReportSubmission = z.infer<typeof reportSubmissionSchema>;

export const extractedDetailKinds = ['place', 'vehicle', 'behaviour'] as const;
export const missingInformationKinds = ['time', 'location', 'people'] as const;

// The AI's interpretation. Always an estimate; kept separate from the user's original words.
export const incidentAnalysisSchema = z.object({
  category: incidentCategorySchema,
  severity: z.enum(severityLevels),
  confidence: z.enum(confidenceLevels),
  extractedDetails: z.array(z.object({
    kind: z.enum(extractedDetailKinds),
    value: z.string(),
  })),
  missingInformation: z.array(z.enum(missingInformationKinds)),
});
export type IncidentAnalysis = z.infer<typeof incidentAnalysisSchema>;

/** @deprecated Legacy screen receipt; use reporting/reportReceiptSchema. */
export const reportReceiptSchema = z.object({
  reportId: z.string(),
  submittedAt: z.iso.datetime({ offset: true }),
  originalText: z.string().min(1),
});
/** @deprecated Legacy screen receipt; use the reporting wire receipt. */
export type ReportReceipt = z.infer<typeof reportReceiptSchema>;

/** One in-memory recording: little-endian 16-bit mono PCM. Never a file. */
export interface VoiceTranscriptionRequest {
  pcm: ArrayBuffer;
  sampleRateHz: number;
  voiceLanguage: VoiceLanguage;
}

/** @deprecated Use TranscribeResponse. */
export type VoiceTranscript = TranscribeResponse;

export interface ReportService {
  /** @deprecated Retained for old screens; API mode deliberately rejects this legacy submission. */
  submitReport(submission: ReportSubmission, context?: { userId: string }): Promise<ReportReceipt>;
  transcribeVoice(request: VoiceTranscriptionRequest, context?: ReportRequestContext): Promise<ReportingServiceResult<TranscribeResponse>>;
  prepareReport(request: PrepareReportRequest, context?: ReportRequestContext): Promise<ReportingServiceResult<PreparationResponse>>;
  createReport(request: CreateReportRequest, idempotencyKey: string, context?: ReportRequestContext): Promise<ReportingServiceResult<ReportingReceipt>>;
  getReport(reportId: string, context?: ReportRequestContext): Promise<ReportingServiceResult<ReportingReceipt>>;
  listReports(request: ReportHistoryRequest, context?: ReportRequestContext): Promise<ReportingServiceResult<ReportHistoryResponse>>;
  withdrawReport(reportId: string, idempotencyKey: string, context?: ReportRequestContext): Promise<ReportingServiceResult<ReportingReceipt>>;
  deleteReport(reportId: string, idempotencyKey: string, context?: ReportRequestContext): Promise<ReportingServiceResult<void>>;
  updateConsent(reportId: string, request: ConsentChangeRequest, idempotencyKey: string, context?: ReportRequestContext): Promise<ReportingServiceResult<ConsentChangeResponse>>;
  addTapDetails(reportId: string, request: TapDetailsRequest, idempotencyKey: string, context?: ReportRequestContext): Promise<ReportingServiceResult<TapDetailsResponse>>;
  getReportFollowups(reportId: string, context?: ReportRequestContext): Promise<ReportingServiceResult<FollowupState>>;
  answerReportFollowups(reportId: string, request: FollowupAnswerRequest, idempotencyKey: string, context?: ReportRequestContext): Promise<ReportingServiceResult<FollowupAnswerResponse>>;
  getConsentNotice(countryCode: string, version: string, locale: 'en' | 'si' | 'ta', context?: ReportRequestContext): Promise<ReportingServiceResult<ConsentNoticeLocale>>;
}

export interface ReportRequestContext {
  userId?: string;
  signal?: AbortSignal;
}

export type ReportingServiceResult<T> =
  | { mode: 'demo'; label: string; data: T }
  | { mode: 'api'; data: T };
