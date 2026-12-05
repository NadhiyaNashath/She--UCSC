import { z } from 'zod';

const uuidSchema = z.string().regex(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);
const countrySchema = z.string().regex(/^[a-z]{2}$/);
const shortTextSchema = z.string().trim().min(1).max(64);
const revisionSchema = z.number().int().min(1).max(2_147_483_647);
const voiceLanguageSchema = z.enum(['si', 'ta', 'en']);
export const REPORT_TEXT_MAX_CODE_POINTS = 2000;
const reportTextSchema = z.string().trim()
  .refine((value) => Array.from(value).length >= 1 && Array.from(value).length <= REPORT_TEXT_MAX_CODE_POINTS, {
    message: 'Text must contain 1 to 2000 characters.',
  })
  .refine((value) => !value.includes('\0'), { message: 'Text cannot contain NUL.' });

const isValidCalendarDate = (value: string) => {
  if (value.slice(0, 4) === '0000') return false;
  try {
    return new Date(`${value}T00:00:00Z`).toISOString().slice(0, 10) === value;
  } catch {
    return false;
  }
};

const calendarDateSchema = z.string()
  .regex(/^\d{4}-\d{2}-\d{2}$/)
  .refine(isValidCalendarDate, { message: 'Expected a valid calendar date.' });

const utcTimestampSchema = z.string()
  .regex(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$/)
  .refine((value) => {
    const datePart = value.slice(0, 10);
    return isValidCalendarDate(datePart) && Number.isFinite(Date.parse(value));
  }, { message: 'Expected a valid UTC timestamp.' });

const reportScopeSchema = z.strictObject({
  country: countrySchema,
  region: shortTextSchema,
});

export const reportTimePeriods = ['morning', 'afternoon', 'evening', 'night', 'late_night', 'unknown'] as const;
export const reportSubjectSchema = z.enum(['me', 'someone_else']);
export const reportInputMethodSchema = z.enum(['text', 'voice']);
export const reportLanguageSchema = z.enum(['si', 'ta', 'en', 'si_en', 'ta_en', 'unknown']);
export const reportLanguageSourceSchema = z.enum(['detected', 'user']);
export const consentChoiceSchema = z.enum(['anonymous', 'share_identity']);
export const locationKindSchema = z.enum(['district', 'coarse_point']);

export const reportTimeSchema = z.strictObject({
  period: z.enum(reportTimePeriods).default('unknown'),
  date: calendarDateSchema.nullable().optional(),
  clock_time: z.string().regex(/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/).nullable().optional(),
  timezone: z.string().min(1).max(64)
    .regex(/^(?:UTC|[A-Za-z_+-]+(?:\/[A-Za-z0-9_+-]+)+)$/)
    .nullable().optional(),
}).superRefine((value, context) => {
  if (value.clock_time != null && value.timezone == null) {
    context.addIssue({ code: 'custom', path: ['timezone'], message: 'Clock time requires a timezone.' });
  }
});

export const districtLocationSchema = z.strictObject({
  kind: z.literal('district'),
  district_id: shortTextSchema,
});

export const transientCoordinatesSchema = z.strictObject({
  kind: z.literal('coordinates'),
  latitude: z.number().finite().min(-90).max(90),
  longitude: z.number().finite().min(-180).max(180),
});

export const prepareLocationSchema = z.discriminatedUnion('kind', [
  districtLocationSchema,
  transientCoordinatesSchema,
]);

export const coarseLocationSchema = z.strictObject({
  kind: z.literal('coarse_point'),
  grid_id: z.string().min(1).max(128),
  centroid_latitude: z.number().finite().min(-90).max(90),
  centroid_longitude: z.number().finite().min(-180).max(180),
  resolution_m: z.literal(1000).default(1000),
});

export const storedLocationSchema = z.discriminatedUnion('kind', [
  districtLocationSchema,
  coarseLocationSchema,
]);

export const prepareReportRequestSchema = reportScopeSchema.extend({
  draft_id: uuidSchema,
  operation_id: uuidSchema,
  source_revision: revisionSchema,
  input_method: reportInputMethodSchema,
  confirmed_text: reportTextSchema,
  transcription_id: uuidSchema.nullable().optional(),
  location: prepareLocationSchema.nullable().optional(),
}).strict().superRefine((value, context) => {
  if (value.input_method === 'voice' && !value.transcription_id) {
    context.addIssue({ code: 'custom', path: ['transcription_id'], message: 'Voice input requires a transcription.' });
  }
  if (value.input_method === 'text' && Object.hasOwn(value, 'transcription_id')) {
    context.addIssue({ code: 'custom', path: ['transcription_id'], message: 'Text input cannot include a transcription.' });
  }
});

export const preparedTextSchema = z.strictObject({
  redacted_source_text: reportTextSchema,
  english_text: reportTextSchema,
  language: reportLanguageSchema,
  language_source: reportLanguageSourceSchema,
  translation_status: z.enum(['translated', 'not_required']),
}).superRefine((value, context) => {
  if (value.translation_status === 'not_required' && value.redacted_source_text !== value.english_text) {
    context.addIssue({ code: 'custom', path: ['english_text'], message: 'Untranslated text must match the source.' });
  }
});

const withLocationDiscriminator = <T extends { location_kind?: 'district' | 'coarse_point' | null; location?: { kind: string } | null }>(
  schema: z.ZodType<T>,
) => schema.superRefine((value, context) => {
  const expected = value.location?.kind ?? null;
  if ((value.location_kind ?? null) !== expected) {
    context.addIssue({ code: 'custom', path: ['location_kind'], message: 'Location kind must match the location.' });
  }
});

export const streetLightingSchema = z.enum(['working', 'dim', 'off_or_broken', 'no_streetlights']);
export const reportContextSchema = z.strictObject({
  status: z.enum(['assessed', 'unavailable']),
  clock_time: z.string().regex(/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/).nullable(),
  period: z.enum(['morning', 'afternoon', 'evening', 'night', 'late_night']).nullable(),
  street_lighting: streetLightingSchema.nullable(),
}).superRefine((value, context) => {
  if (value.status === 'unavailable' && (value.clock_time || value.period || value.street_lighting)) {
    context.addIssue({ code: 'custom', message: 'Unavailable assessment cannot contain findings.' });
  }
});
export type StreetLighting = z.infer<typeof streetLightingSchema>;
export type ReportContextAssessment = z.infer<typeof reportContextSchema>;

export const preparationResponseSchema = withLocationDiscriminator(
  preparedTextSchema.extend({
    preparation_id: uuidSchema,
    draft_id: uuidSchema,
    source_revision: revisionSchema,
    country: countrySchema,
    region: shortTextSchema,
    status: z.literal('ready'),
    created_at: utcTimestampSchema,
    expires_at: utcTimestampSchema,
    location_kind: locationKindSchema.nullable().optional(),
    location: storedLocationSchema.nullable().optional(),
    integrity_context: reportContextSchema.nullable().optional(),
  }).strict().superRefine((value, context) => {
    if (Date.parse(value.expires_at) <= Date.parse(value.created_at)) {
      context.addIssue({ code: 'custom', path: ['expires_at'], message: 'Expiry must follow creation.' });
    }
  }),
);

export const createReportRequestSchema = reportScopeSchema.extend({
  street_lighting: streetLightingSchema.nullable().optional(),
  preparation_id: uuidSchema,
  source_revision: revisionSchema,
  subject: reportSubjectSchema,
  time: reportTimeSchema.nullable().optional(),
  consent_notice_version: shortTextSchema,
  notice_locale: voiceLanguageSchema,
  identity_sharing: consentChoiceSchema.default('anonymous'),
}).strict();

export const consentDecisionSchema = z.strictObject({
  choice: consentChoiceSchema,
  consent_notice_version: shortTextSchema,
  notice_locale: voiceLanguageSchema,
  decided_at: utcTimestampSchema,
});

export const reportReceiptSchema = withLocationDiscriminator(
  preparedTextSchema.extend({
    report_id: uuidSchema,
    reference_code: z.string().regex(/^[A-Z0-9-]{8,32}$/),
    status: z.enum(['received', 'withdrawn']),
    received_at: utcTimestampSchema,
    source_revision: revisionSchema,
    input_method: reportInputMethodSchema,
    subject: reportSubjectSchema,
    country: countrySchema,
    region: shortTextSchema,
    time: reportTimeSchema.nullable().optional(),
    location_kind: locationKindSchema.nullable().optional(),
    location: storedLocationSchema.nullable().optional(),
    consent: consentDecisionSchema,
  }).strict(),
);

const guidanceLanguageSchema = z.enum(['si', 'ta', 'en']);
const guidanceNoticeSchema = z.object({
  si: z.string().min(1).max(100).nullish(),
  ta: z.string().min(1).max(100).nullish(),
  en: z.string().min(1).max(100).nullish(),
}).passthrough();

const guidanceResourceSchema = z.object({
  resource_id: uuidSchema,
  category: z.enum(['counseling', 'legal_aid', 'shelter', 'helpline', 'police', 'women_bureau', 'medical']).nullish(),
  display_name: z.string().min(1).max(200).nullish(),
  display_language: guidanceLanguageSchema.nullish(),
  contact_details: z.object({
    phones: z.array(z.string().min(1).max(200)).max(5).nullish().transform((value) => value ?? []),
    emails: z.array(z.string().min(1).max(200)).max(5).nullish().transform((value) => value ?? []),
    websites: z.array(z.string().min(1).max(200)).max(5).nullish().transform((value) => value ?? []),
    addresses: z.partialRecord(guidanceLanguageSchema, z.string().min(1).max(500).nullable())
      .nullish().transform((value) => value ?? {}),
  }).passthrough().nullish(),
  hours: z.string().max(300).nullish(),
  hours_language: guidanceLanguageSchema.nullish(),
  source_url: z.string().min(9).max(2048).regex(/^https:\/\//).nullish(),
}).passthrough();

const guidanceLegalPassageSchema = z.object({
  source_id: uuidSchema,
  chunk_id: uuidSchema,
  title: z.string().min(1).max(200).nullish(),
  citation: z.string().min(1).max(700).nullish(),
  source_url: z.string().min(9).max(2048).regex(/^https:\/\//).nullish(),
  language: guidanceLanguageSchema.nullish(),
  version: z.string().min(1).max(100).nullish(),
  verified_at: z.string().min(20).max(40).nullish(),
  passage: z.string().max(1000).nullish(),
  relevance_score: z.number().min(0).max(1).nullish(),
  demo: z.boolean().nullish(),
}).passthrough();

export const reportGuidanceResponseSchema = z.object({
  status: z.enum(['ready', 'pending', 'unavailable', 'lookup_failed']),
  reason_codes: z.array(z.enum(['support_lookup_failed', 'legal_lookup_failed'])).max(2)
    .nullish().transform((value) => value ?? []),
  language: guidanceLanguageSchema,
  resources: z.array(guidanceResourceSchema).max(60).nullish().transform((value) => value ?? []),
  legal_passages: z.array(guidanceLegalPassageSchema).max(10).nullish().transform((value) => value ?? []),
  notice: guidanceNoticeSchema.nullish(),
  localized_notice: z.string().min(1).max(100).nullish(),
}).passthrough();
export type ReportGuidanceResponse = z.infer<typeof reportGuidanceResponseSchema>;

// The live GET route currently returns ReportReceipt; the written contract's
// ReportDetail response is not wired to that route yet.
export const getReportResponseSchema = reportReceiptSchema;

export const reportHistoryRequestSchema = z.strictObject({
  cursor: z.string().min(1).max(256).nullable().optional(),
  limit: z.number().int().min(1).max(50).default(20),
});
export const reportHistoryResponseSchema = z.strictObject({
  items: z.array(z.strictObject({
    report_id: uuidSchema,
    reference_code: z.string().regex(/^[A-Z0-9-]{8,32}$/),
    country: countrySchema,
    region: shortTextSchema,
    received_at: utcTimestampSchema,
    status: z.enum(['received', 'escalated', 'in_review', 'info_requested', 'confirmed', 'dismissed', 'withdrawn']),
    severity: z.enum(['low', 'medium', 'high']).nullable().default(null),
    redacted_source_text: reportTextSchema,
    analysis_state: z.enum(['pending', 'completed', 'failed']).nullable(),
    integrity_state: z.enum(['pending', 'processing', 'completed', 'partial', 'blocked', 'failed', 'cancelled']).nullable(),
    integrity_status: z.enum(['under_review', 'needs_more_information', 'possible_duplicate']).nullable().optional(),
  })).max(50),
  next_cursor: z.string().min(1).max(256).nullable(),
});
export type ReportHistoryRequest = z.input<typeof reportHistoryRequestSchema>;
export type ReportHistoryResponse = z.infer<typeof reportHistoryResponseSchema>;

export const consentChangeRequestSchema = z.strictObject({
  share_identity: z.boolean(),
  notice_version: shortTextSchema,
  notice_locale: voiceLanguageSchema,
});

export const consentChangeResponseSchema = z.strictObject({
  consent_id: uuidSchema,
  replayed: z.boolean(),
});

export const tapDetailsRequestSchema = z.strictObject({
  lighting: z.enum(['daylight', 'well_lit', 'dim', 'dark', 'unknown', 'prefer_not_to_say']).nullable().optional(),
  crowd: z.enum(['crowded', 'some_people', 'quiet', 'alone', 'unknown', 'prefer_not_to_say']).nullable().optional(),
  setting: z.enum(['street', 'public_transport', 'stop_or_station', 'workplace_or_education', 'indoor_public_place', 'other', 'unknown', 'prefer_not_to_say']).nullable().optional(),
  transport: z.enum(['walking', 'bus', 'train', 'three_wheeler', 'taxi_or_ride_hail', 'private_vehicle', 'none', 'other', 'unknown', 'prefer_not_to_say']).nullable().optional(),
}).refine((value) => Object.values(value).some((answer) => answer != null), {
  message: 'At least one tap answer is required.',
});

export const tapDetailsResponseSchema = z.strictObject({
  addition_id: uuidSchema,
  created: z.boolean(),
  kind: z.literal('tap_details'),
});

// Follow-up questions after a report (backend migration 022). Choices only: the app never
// sends typed text, so no answer needs redaction. Every question can be skipped.
export const followupOptionSchema = z.strictObject({
  option_id: z.string().min(1).max(64),
  label: z.string().min(1).max(120),
});

export const followupQuestionSchema = z.strictObject({
  question_id: uuidSchema,
  prompt: z.string().min(1).max(500),
  language: z.enum(['si', 'ta', 'en']),
  answer_type: z.literal('single_choice'),
  options: z.array(followupOptionSchema).min(2).max(8),
  skippable: z.literal(true),
}).refine((question) => new Set(question.options.map((option) => option.option_id)).size === question.options.length, {
  message: 'Option IDs must be unique.',
});

export const followupStateSchema = z.strictObject({
  report_id: uuidSchema,
  state: z.enum(['pending', 'ready', 'unavailable', 'complete']),
  rounds_used: z.number().int().min(0).max(2),
  round: z.number().int().min(1).max(2).optional(),
  question_set_id: uuidSchema.optional(),
  questions: z.array(followupQuestionSchema).max(3),
  retry_after_seconds: z.number().int().min(1).max(300).optional(),
}).refine((value) => (value.state === 'ready') === (value.questions.length > 0
  && value.round !== undefined && value.question_set_id !== undefined), {
  message: 'Only a ready state carries an issued question set.',
});

export const followupAnswerRequestSchema = z.strictObject({
  question_set_id: uuidSchema,
  round: z.number().int().min(1).max(2),
  skip_round: z.boolean(),
  answers: z.array(z.strictObject({ question_id: uuidSchema, option_id: z.string().min(1).max(64) })).max(3),
}).refine((value) => value.skip_round === (value.answers.length === 0), {
  message: 'Skip sends no answers; otherwise at least one answer is required.',
});

export const followupAnswerResponseSchema = z.strictObject({
  addition_id: uuidSchema,
  created: z.boolean(),
  kind: z.enum(['followup_answers', 'followup_skipped']),
});

export const consentNoticeLocaleSchema = z.strictObject({
  published: z.literal(true),
  text_needs_native_review: z.boolean(),
  title: z.string().min(1),
  intro: z.string().min(1),
  option_anonymous_label: z.string().min(1),
  option_anonymous_text: z.string().min(1),
  option_share_label: z.string().min(1),
  option_share_text: z.string().min(1),
  footer: z.string().min(1),
});

export const consentNoticeLocalesSchema = z.strictObject({
  en: consentNoticeLocaleSchema,
  si: consentNoticeLocaleSchema,
  ta: consentNoticeLocaleSchema,
});

export const countryConsentNoticesSchema = z.record(
  z.string().min(1).max(64),
  consentNoticeLocalesSchema,
);

export const reportErrorCodes = [
  'MALFORMED_REQUEST', 'VALIDATION_FAILED', 'AUDIO_TOO_LONG', 'AUDIO_INVALID', 'AUDIO_FORMAT_UNSUPPORTED',
  'NO_SPEECH', 'TRANSCRIPT_TOO_LONG', 'REDACTED_TEXT_EMPTY', 'TRANSLATION_TOO_LONG', 'COUNTRY_OR_REGION_INVALID',
  'DISTRICT_INVALID', 'CONSENT_NOTICE_INVALID', 'ANSWER_INVALID', 'AUTH_REQUIRED', 'SESSION_INVALID',
  'TRAVELLER_REQUIRED', 'RESOURCE_NOT_FOUND', 'IDEMPOTENCY_CONFLICT', 'OPERATION_IN_PROGRESS',
  'PREPARATION_STALE', 'PREPARATION_CONSUMED', 'SCOPE_MISMATCH', 'REPORT_ALREADY_CREATED', 'REPORT_WITHDRAWN',
  'FOLLOWUP_ROUND_CLOSED', 'QUESTION_SET_STALE', 'CONSENT_NOTICE_CHANGED', 'TRANSCRIPTION_IN_PROGRESS',
  'TRANSCRIPTION_ALREADY_USED', 'PREPARATION_EXPIRED', 'TRANSCRIPTION_RESULT_UNAVAILABLE', 'AUDIO_TOO_LARGE',
  'REQUEST_TOO_LARGE', 'TRANSCRIPTION_RATE_LIMITED', 'RATE_LIMITED', 'INTERNAL_ERROR', 'TRANSCRIPTION_FAILED',
  'TRANSLATION_FAILED', 'TRANSLATION_INVALID', 'NAME_REDACTION_FAILED', 'NAME_REDACTION_INVALID',
  'PROCESSING_UNAVAILABLE', 'STORAGE_UNAVAILABLE', 'PRIVACY_CONFIGURATION_UNAVAILABLE', 'PREPARE_TIMEOUT',
  'ADDITION_PROCESSING_TIMEOUT', 'PROCESSING_TIMEOUT',
] as const;

const errorKeyGroups = {
  validation: ['MALFORMED_REQUEST', 'VALIDATION_FAILED', 'AUDIO_TOO_LONG', 'AUDIO_INVALID', 'AUDIO_FORMAT_UNSUPPORTED', 'NO_SPEECH', 'TRANSCRIPT_TOO_LONG', 'REDACTED_TEXT_EMPTY', 'TRANSLATION_TOO_LONG', 'COUNTRY_OR_REGION_INVALID', 'DISTRICT_INVALID', 'CONSENT_NOTICE_INVALID', 'ANSWER_INVALID'],
  unauthorized: ['AUTH_REQUIRED', 'SESSION_INVALID'],
  forbidden: ['TRAVELLER_REQUIRED'],
  notFound: ['RESOURCE_NOT_FOUND'],
  conflict: ['IDEMPOTENCY_CONFLICT', 'OPERATION_IN_PROGRESS', 'PREPARATION_STALE', 'PREPARATION_CONSUMED', 'SCOPE_MISMATCH', 'REPORT_ALREADY_CREATED', 'REPORT_WITHDRAWN', 'FOLLOWUP_ROUND_CLOSED', 'QUESTION_SET_STALE', 'CONSENT_NOTICE_CHANGED', 'TRANSCRIPTION_IN_PROGRESS', 'TRANSCRIPTION_ALREADY_USED'],
  expired: ['PREPARATION_EXPIRED', 'TRANSCRIPTION_RESULT_UNAVAILABLE'],
  tooLarge: ['AUDIO_TOO_LARGE', 'REQUEST_TOO_LARGE'],
  rateLimited: ['TRANSCRIPTION_RATE_LIMITED'],
  audioFormat: ['AUDIO_FORMAT_UNSUPPORTED'],
  rateLimit: ['RATE_LIMITED'],
  generic: ['INTERNAL_ERROR'],
  processingFailed: ['TRANSCRIPTION_FAILED', 'TRANSLATION_FAILED', 'TRANSLATION_INVALID', 'NAME_REDACTION_FAILED', 'NAME_REDACTION_INVALID'],
  unavailable: ['PROCESSING_UNAVAILABLE', 'STORAGE_UNAVAILABLE', 'PRIVACY_CONFIGURATION_UNAVAILABLE'],
  tryAgain: ['PREPARE_TIMEOUT', 'ADDITION_PROCESSING_TIMEOUT'],
  processingTimeout: ['PROCESSING_TIMEOUT'],
} as const;

const reportErrorMessageKey = (code: typeof reportErrorCodes[number]) => {
  const group = Object.entries(errorKeyGroups)
    .filter(([, codes]) => codes.some((candidate) => candidate === code))
    .at(-1)?.[0];
  return `reporting.errors.${group ?? 'generic'}`;
};

const reportErrorSchemaBase = z.strictObject({
  code: z.enum(reportErrorCodes),
  message_key: z.string().regex(/^reporting\.errors\.[A-Za-z]+$/),
  retryable: z.boolean(),
  retry_after_seconds: z.number().int().min(1).max(3600).nullable().optional(),
  field_paths: z.array(z.string().regex(/^[a-z_]+(?:\.(?:[a-z_]+|[0-9]+))*$/).max(128)).max(32).nullable().optional(),
});

export const reportErrorSchema = reportErrorSchemaBase.refine(
  (error) => error.message_key === reportErrorMessageKey(error.code),
  { path: ['message_key'], message: 'Message key must match the error code.' },
);

export const reportErrorEnvelopeSchema = z.strictObject({
  error: reportErrorSchema,
});

// POST /reports/transcribe: raw 16-bit mono PCM in, an editable transcript out.
// needs_review marks a part the speech model was unsure of; it is not a calibrated confidence.
export type VoiceLanguage = z.infer<typeof voiceLanguageSchema>;
export const TRANSCRIPTION_MAX_SECONDS = 55;
export const transcribeResponseSchema = z.strictObject({
  transcription_id: uuidSchema,
  transcript: z.string().trim().min(1).max(REPORT_TEXT_MAX_CODE_POINTS),
  segments: z.array(z.strictObject({
    start_seconds: z.number().min(0).max(TRANSCRIPTION_MAX_SECONDS),
    end_seconds: z.number().min(0).max(TRANSCRIPTION_MAX_SECONDS),
    avg_logprob: z.number().max(0).nullable(),
    no_speech_prob: z.number().min(0).max(1).nullable(),
    needs_review: z.boolean(),
  })).max(2000),
});
export type TranscribeResponse = z.infer<typeof transcribeResponseSchema>;

export type PrepareReportRequest = z.input<typeof prepareReportRequestSchema>;
export type PreparationResponse = z.infer<typeof preparationResponseSchema>;
export type CreateReportRequest = z.input<typeof createReportRequestSchema>;
export type ConsentChangeRequest = z.input<typeof consentChangeRequestSchema>;
export type ConsentChangeResponse = z.infer<typeof consentChangeResponseSchema>;
export type TapDetailsRequest = z.input<typeof tapDetailsRequestSchema>;
export type TapDetailsResponse = z.infer<typeof tapDetailsResponseSchema>;
export type FollowupQuestion = z.infer<typeof followupQuestionSchema>;
export type FollowupState = z.infer<typeof followupStateSchema>;
export type FollowupAnswerRequest = z.input<typeof followupAnswerRequestSchema>;
export type FollowupAnswerResponse = z.infer<typeof followupAnswerResponseSchema>;
export type ReportReceipt = z.infer<typeof reportReceiptSchema>;
export type ConsentNoticeLocale = z.infer<typeof consentNoticeLocaleSchema>;
export type ReportError = z.infer<typeof reportErrorSchema>;
export type ReportErrorEnvelope = z.infer<typeof reportErrorEnvelopeSchema>;
