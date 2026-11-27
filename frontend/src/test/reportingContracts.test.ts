import {
  consentChangeRequestSchema,
  consentChangeResponseSchema,
  consentNoticeLocaleSchema,
  countryConsentNoticesSchema,
  createReportRequestSchema,
  getReportResponseSchema,
  prepareReportRequestSchema,
  preparationResponseSchema,
  reportErrorEnvelopeSchema,
  reportReceiptSchema,
  tapDetailsRequestSchema,
} from '../services/contracts/reporting';

const draftId = '00000000-0000-4000-8000-000000000001';
const operationId = '00000000-0000-4000-8000-000000000002';
const preparationId = '00000000-0000-4000-8000-000000000003';
const reportId = '00000000-0000-4000-8000-000000000006';
const sampleText = '[REDACTED] Fictional incident description.';

const prepareRequest = {
  draft_id: draftId,
  operation_id: operationId,
  country: 'lk',
  region: 'lk',
  source_revision: 1,
  input_method: 'text',
  confirmed_text: sampleText,
};

const prepared = {
  preparation_id: preparationId,
  draft_id: draftId,
  source_revision: 1,
  country: 'lk',
  region: 'lk',
  status: 'ready',
  created_at: '2026-11-25T10:00:00Z',
  expires_at: '2026-11-25T10:30:00Z',
  redacted_source_text: sampleText,
  english_text: sampleText,
  language: 'en',
  language_source: 'detected',
  translation_status: 'not_required',
  location_kind: 'coarse_point',
  location: {
    kind: 'coarse_point',
    grid_id: 'schema-fixture-cell',
    centroid_latitude: 0.0045,
    centroid_longitude: 0.0045,
    resolution_m: 1000,
  },
};

const receipt = {
  report_id: reportId,
  reference_code: 'SS-2026-0001',
  status: 'received',
  received_at: '2026-11-25T10:01:00Z',
  source_revision: 1,
  input_method: 'text',
  subject: 'someone_else',
  country: 'lk',
  region: 'lk',
  redacted_source_text: sampleText,
  english_text: sampleText,
  language: 'en',
  language_source: 'detected',
  translation_status: 'not_required',
  location_kind: 'coarse_point',
  location: prepared.location,
  consent: {
    choice: 'anonymous',
    consent_notice_version: 'v1',
    notice_locale: 'en',
    decided_at: '2026-11-25T10:01:00Z',
  },
};

describe('reporting wire schemas', () => {
  it('accepts contract prepare/create/detail and consent examples', () => {
    expect(prepareReportRequestSchema.parse(prepareRequest)).toMatchObject(prepareRequest);
    expect(preparationResponseSchema.parse(prepared)).toMatchObject(prepared);
    expect(createReportRequestSchema.parse({
      country: 'lk',
      region: 'lk',
      preparation_id: preparationId,
      source_revision: 1,
      subject: 'someone_else',
      time: { period: 'evening', date: '2026-11-24' },
      consent_notice_version: 'v1',
      notice_locale: 'en',
    })).toMatchObject({ identity_sharing: 'anonymous' });
    expect(tapDetailsRequestSchema.parse({ lighting: 'unknown', crowd: 'quiet' })).toEqual({
      lighting: 'unknown',
      crowd: 'quiet',
    });
    expect(consentChangeRequestSchema.parse({
      share_identity: false,
      notice_version: 'v1',
      notice_locale: 'ta',
    })).toEqual({ share_identity: false, notice_version: 'v1', notice_locale: 'ta' });
  });

  it('accepts only transient raw coordinates on the prepare request', () => {
    expect(prepareReportRequestSchema.safeParse({
      ...prepareRequest,
      location: { kind: 'coordinates', latitude: 6.9, longitude: 79.8 },
    }).success).toBe(true);
    expect(prepareReportRequestSchema.safeParse({
      ...prepareRequest,
      input_method: 'text',
      transcription_id: null,
    }).success).toBe(false);
    expect(createReportRequestSchema.safeParse({
      country: 'lk',
      region: 'lk',
      preparation_id: preparationId,
      source_revision: 1,
      subject: 'me',
      consent_notice_version: 'v1',
      notice_locale: 'en',
      latitude: 6.9,
      longitude: 79.8,
    }).success).toBe(false);
  });

  it('validates receipt, live GET and live mutation response shapes strictly', () => {
    expect(reportReceiptSchema.parse(receipt)).toMatchObject(receipt);
    expect(getReportResponseSchema.parse(receipt)).toMatchObject(receipt);
    expect(consentChangeResponseSchema.parse({
      consent_id: '00000000-0000-4000-8000-000000000007',
      replayed: true,
    }).replayed).toBe(true);
    expect(reportReceiptSchema.safeParse({ ...receipt, latitude: 6.9 }).success).toBe(false);
    expect(reportReceiptSchema.safeParse({ ...receipt, location_kind: 'district' }).success).toBe(false);
  });

  it('matches country notice locale and fixed error envelope fields', () => {
    const notice = {
      published: true,
      text_needs_native_review: false,
      title: 'Consent',
      intro: 'Notice introduction.',
      option_anonymous_label: 'Keep my identity private',
      option_anonymous_text: 'Your identity remains private.',
      option_share_label: 'Share my identity',
      option_share_text: 'The reviewer can see your name and email.',
      footer: 'You can change this later.',
    };
    expect(consentNoticeLocaleSchema.safeParse(notice).success).toBe(true);
    expect(countryConsentNoticesSchema.safeParse({
      v1: {
        en: notice,
        si: { ...notice, text_needs_native_review: true },
        ta: { ...notice, text_needs_native_review: true },
      },
    }).success).toBe(true);
    expect(countryConsentNoticesSchema.safeParse({
      v1: { en: notice, si: notice },
    }).success).toBe(false);

    expect(reportErrorEnvelopeSchema.safeParse({
      error: {
        code: 'PREPARE_TIMEOUT',
        message_key: 'reporting.errors.tryAgain',
        retryable: true,
      },
    }).success).toBe(true);
    expect(reportErrorEnvelopeSchema.safeParse({
      error: {
        code: 'PREPARE_TIMEOUT',
        message_key: 'reporting.errors.generic',
        retryable: true,
      },
    }).success).toBe(false);
    expect(reportErrorEnvelopeSchema.safeParse({
      error: { code: 'INTERNAL_ERROR', message_key: 'reporting.errors.generic', retryable: true, input: 'private' },
    }).success).toBe(false);
  });

  it('enforces text bounds by Unicode code point and rejects invalid time fields', () => {
    expect(prepareReportRequestSchema.safeParse({ ...prepareRequest, confirmed_text: '🙂'.repeat(2000) }).success).toBe(true);
    expect(prepareReportRequestSchema.safeParse({ ...prepareRequest, confirmed_text: '🙂'.repeat(2001) }).success).toBe(false);
    expect(prepareReportRequestSchema.safeParse({ ...prepareRequest, confirmed_text: ' \t ' }).success).toBe(false);
    expect(createReportRequestSchema.safeParse({
      country: 'lk',
      region: 'lk',
      preparation_id: preparationId,
      source_revision: 1,
      subject: 'me',
      time: { clock_time: '10:30' },
      consent_notice_version: 'v1',
      notice_locale: 'en',
    }).success).toBe(false);
    expect(createReportRequestSchema.safeParse({
      country: 'lk',
      region: 'lk',
      preparation_id: preparationId,
      source_revision: 1,
      subject: 'me',
      time: { period: 'not_sure' },
      consent_notice_version: 'v1',
      notice_locale: 'en',
    }).success).toBe(false);
    expect(createReportRequestSchema.safeParse({
      country: 'lk',
      region: 'lk',
      preparation_id: preparationId,
      source_revision: 1,
      subject: 'me',
      time: { date: '2026-02-30' },
      consent_notice_version: 'v1',
      notice_locale: 'en',
    }).success).toBe(false);
  });
});
