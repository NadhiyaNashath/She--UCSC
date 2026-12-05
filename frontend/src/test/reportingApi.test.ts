import { env } from '../config/env';
import { reportErrorKey } from '../features/reporting/reportErrors';
import { getSupabaseClient } from '../services/auth/supabaseClient';
import { ApiError } from '../services/api/ApiError';
import { reportGuidanceResponseSchema } from '../services/contracts/reporting';
import {
  addTapDetails,
  createReport,
  deleteReport,
  getConsentNotice,
  getReport,
  getReportGuidance,
  listReports,
  prepareReport,
  updateConsent,
  withdrawReport,
} from '../services/api/reporting';
import type { CreateReportRequest, PrepareReportRequest } from '../services/contracts/reporting';

jest.mock('../services/auth/supabaseClient', () => ({ getSupabaseClient: jest.fn() }));

const OWNER = '11111111-1111-4111-8111-111111111111';
const DRAFT = '00000000-0000-4000-8000-000000000001';
const OPERATION = '00000000-0000-4000-8000-000000000002';
const PREPARATION = '00000000-0000-4000-8000-000000000003';
const REPORT = '00000000-0000-4000-8000-000000000006';
const CREATE_KEY = '00000000-0000-4000-8000-000000000010';
const WITHDRAW_KEY = '00000000-0000-4000-8000-000000000011';
const DELETE_KEY = '00000000-0000-4000-8000-000000000012';
const CONSENT_KEY = '00000000-0000-4000-8000-000000000013';
const DETAILS_KEY = '00000000-0000-4000-8000-000000000014';
const TEXT = '[REDACTED] Fictional incident description.';
const preparedText = {
  redacted_source_text: TEXT,
  english_text: TEXT,
  language: 'en',
  language_source: 'detected',
  translation_status: 'not_required',
};
const preparation = {
  preparation_id: PREPARATION,
  draft_id: DRAFT,
  source_revision: 1,
  country: 'lk',
  region: 'lk',
  status: 'ready',
  created_at: '2026-11-25T10:00:00Z',
  expires_at: '2026-11-25T10:30:00Z',
  ...preparedText,
};
const receipt = {
  report_id: REPORT,
  reference_code: 'SS-2026-0001',
  status: 'received',
  received_at: '2026-11-25T10:01:00Z',
  source_revision: 1,
  input_method: 'text',
  subject: 'someone_else',
  country: 'lk',
  region: 'lk',
  ...preparedText,
  consent: {
    choice: 'anonymous',
    consent_notice_version: 'v1',
    notice_locale: 'en',
    decided_at: '2026-11-25T10:01:00Z',
  },
};
const prepareRequest = {
  draft_id: DRAFT,
  operation_id: OPERATION,
  country: 'lk',
  region: 'lk',
  source_revision: 1,
  input_method: 'text',
  confirmed_text: TEXT,
} satisfies PrepareReportRequest;
const createRequest = {
  country: 'lk',
  region: 'lk',
  preparation_id: PREPARATION,
  source_revision: 1,
  subject: 'someone_else',
  time: { period: 'evening', date: '2026-11-24' },
  consent_notice_version: 'v1',
  notice_locale: 'en',
} satisfies CreateReportRequest;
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
const guidanceNotice = {
  si: 'මෙය සාමාන්‍ය තොරතුරු පමණක් වන අතර නීති උපදෙස් නොවේ.',
  ta: 'இது பொதுவான தகவல் மட்டுமே; சட்ட ஆலோசனை அல்ல.',
  en: 'General information only; not legal advice.',
};
const guidance = {
  status: 'ready',
  reason_codes: [],
  language: 'en',
  resources: [{
    resource_id: '00000000-0000-4000-8000-000000000503',
    category: 'helpline',
    display_name: 'Fictional Helpline',
    display_language: 'en',
    contact_details: {
      phones: ['0110000000'],
      emails: [],
      websites: ['https://example.invalid/support'],
      addresses: {},
    },
    hours: '24/7',
    hours_language: 'en',
    source_url: 'https://example.invalid/support',
  }],
  legal_passages: [{
    source_id: '00000000-0000-4000-8000-000000000504',
    chunk_id: '00000000-0000-4000-8000-000000000505',
    title: 'Fictional legal source',
    citation: 'Fixture Act, Section 1',
    source_url: 'https://example.invalid/legal',
    language: 'en',
    version: '1.0',
    verified_at: '2026-01-01T00:00:00Z',
    passage: 'Fictional verified passage.',
    relevance_score: 1,
    demo: true,
  }],
  notice: guidanceNotice,
  localized_notice: guidanceNotice.en,
};
const guidanceUrl = `https://reports.example.invalid/reports/${REPORT}/guidance`;
const getSession = jest.fn();
const session = {
  user: { id: OWNER },
  access_token: 'test-user-access',
  refresh_token: 'test-user-refresh',
  expires_at: Math.floor(Date.now() / 1000) + 3600,
};

function response(body: unknown, status = 200, headers?: Record<string, string>) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(headers),
    text: jest.fn(async () => body === undefined ? '' : JSON.stringify(body)),
  } as unknown as Response;
}

describe('reporting API adapters', () => {
  const originalEnvironment = { ...env };

  beforeEach(() => {
    env.apiBaseUrl = 'https://reports.example.invalid';
    env.apiPrefix = '';
    getSession.mockReset().mockResolvedValue({ data: { session }, error: null });
    jest.mocked(getSupabaseClient).mockReturnValue({
      auth: { getSession },
    } as unknown as ReturnType<typeof getSupabaseClient>);
    jest.spyOn(global, 'fetch').mockRejectedValue(new Error('Unexpected mocked-fetch call.'));
  });

  afterEach(() => {
    Object.assign(env, originalEnvironment);
    jest.restoreAllMocks();
    jest.useRealTimers();
  });

  it('fetches owner history with an authenticated POST and a body cursor', async () => {
    const page = { items: [{ report_id: REPORT, reference_code: receipt.reference_code,
      country: 'lk', region: 'lk', received_at: receipt.received_at, status: 'received',
      redacted_source_text: TEXT, severity: 'high', analysis_state: 'completed', integrity_state: 'pending',
      integrity_status: 'under_review' }], next_cursor: null };
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValueOnce(response(page));
    await expect(listReports({ cursor: 'private-cursor', limit: 20 }, undefined, OWNER)).resolves.toEqual(page);
    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe('https://reports.example.invalid/reports/history');
    expect(options?.method).toBe('POST');
    expect(JSON.parse(options?.body as string)).toEqual({ cursor: 'private-cursor', limit: 20 });
    expect((options?.headers as Headers).get('Authorization')).toBe('Bearer test-user-access');
    await expect(listReports({ limit: 51 })).rejects.toMatchObject({ kind: 'validation' });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it('fetches report guidance from the configured API base with the user bearer token', async () => {
    const diagnosticLog = jest.spyOn(console, 'info').mockImplementation(() => undefined);
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValueOnce(response(guidance));

    await expect(getReportGuidance(REPORT)).resolves.toEqual(guidance);

    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe(guidanceUrl);
    expect(options?.method ?? 'GET').toBe('GET');
    expect((options?.headers as Headers).get('Authorization')).toBe('Bearer test-user-access');
    expect(diagnosticLog).toHaveBeenCalledWith('[ReportGuidance API]', {
      url: guidanceUrl,
      authorizationAttached: true,
      status: 200,
      failure: null,
    });
  });

  it('accepts backend guidance payload extras and nullable fields', () => {
    const payload = {
      ...guidance,
      resources: [{
        ...guidance.resources[0],
        source_url: null,
        hours: null,
        future_card_field: true,
        contact_details: {
          ...guidance.resources[0].contact_details,
          phones: null,
          future_contact_field: 'ignored',
        },
      }],
      legal_passages: [{
        ...guidance.legal_passages[0],
        source_url: null,
        future_passage_field: 'ignored',
      }],
      notice: { ...guidanceNotice, future_notice_field: 'ignored' },
      localized_notice: null,
      future_response_field: { sample: true },
    };

    const parsed = reportGuidanceResponseSchema.safeParse(payload);

    expect(parsed.success).toBe(true);
    if (parsed.success) {
      expect(parsed.data.resources[0].hours).toBeNull();
      expect(parsed.data.resources[0].contact_details?.phones).toEqual([]);
      expect(parsed.data.legal_passages[0].source_url).toBeNull();
      expect(parsed.data.future_response_field).toEqual({ sample: true });
    }
  });

  it('logs guidance failure class, URL, auth presence and status without response content', async () => {
    const diagnosticLog = jest.spyOn(console, 'info').mockImplementation(() => undefined);
    jest.spyOn(global, 'fetch')
      .mockResolvedValueOnce(response({ detail: 'do not log this body' }, 401))
      .mockResolvedValueOnce(response({ status: 'ready' }))
      .mockRejectedValueOnce(new Error('do not log this network detail'));

    await expect(getReportGuidance(REPORT)).rejects.toMatchObject({ kind: 'unauthorized' });
    await expect(getReportGuidance(REPORT)).rejects.toMatchObject({ kind: 'invalid-response' });
    await expect(getReportGuidance(REPORT)).rejects.toMatchObject({ kind: 'network' });

    expect(diagnosticLog.mock.calls).toEqual([
      ['[ReportGuidance API]', {
        url: guidanceUrl,
        authorizationAttached: true,
        status: 401,
        failure: 'non_ok_response',
      }],
      ['[ReportGuidance API]', {
        url: guidanceUrl,
        authorizationAttached: true,
        status: 200,
        failure: 'response_validation_error',
      }],
      ['[ReportGuidance API]', {
        url: guidanceUrl,
        authorizationAttached: true,
        status: null,
        failure: 'network_error',
      }],
    ]);
  });

  it('rejects history with unexpected private fields', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValueOnce(response({ items: [], next_cursor: null, owner_hash: 'private' }));
    await expect(listReports({})).rejects.toMatchObject({ kind: 'invalid-response' });
  });

  it('uses the live route paths, methods, auth token and idempotency headers', async () => {
    const fetch = jest.spyOn(global, 'fetch')
      .mockResolvedValueOnce(response(preparation))
      .mockResolvedValueOnce(response(receipt, 201))
      .mockResolvedValueOnce(response(receipt))
      .mockResolvedValueOnce(response(receipt))
      .mockResolvedValueOnce(response(undefined, 204))
      .mockResolvedValueOnce(response({ consent_id: '00000000-0000-4000-8000-000000000007', replayed: false }))
      .mockResolvedValueOnce(response({ addition_id: '00000000-0000-4000-8000-000000000008', created: true, kind: 'tap_details' }))
      .mockResolvedValueOnce(response({
        code: 'lk',
        reporting: { consent_notices: { v1: { en: notice, si: { ...notice, text_needs_native_review: true }, ta: { ...notice, text_needs_native_review: true } } } },
      }));

    await expect(prepareReport(prepareRequest)).resolves.toMatchObject({ preparation_id: PREPARATION });
    await expect(createReport(createRequest, CREATE_KEY)).resolves.toMatchObject({ report_id: REPORT });
    await expect(getReport(REPORT)).resolves.toMatchObject({ report_id: REPORT });
    await expect(withdrawReport(REPORT, WITHDRAW_KEY)).resolves.toMatchObject({ report_id: REPORT });
    await expect(deleteReport(REPORT, DELETE_KEY)).resolves.toBeUndefined();
    await expect(updateConsent(REPORT, { share_identity: true, notice_version: 'v1', notice_locale: 'en' }, CONSENT_KEY))
      .resolves.toMatchObject({ replayed: false });
    await expect(addTapDetails(REPORT, { lighting: 'unknown' }, DETAILS_KEY))
      .resolves.toMatchObject({ kind: 'tap_details' });
    await expect(getConsentNotice('lk', 'v1', 'en')).resolves.toEqual(notice);

    const expectedRequests = [
      ['POST', 'https://reports.example.invalid/reports/prepare', undefined],
      ['POST', 'https://reports.example.invalid/reports', CREATE_KEY],
      ['GET', 'https://reports.example.invalid/reports/' + REPORT, undefined],
      ['POST', 'https://reports.example.invalid/reports/' + REPORT + '/withdraw', WITHDRAW_KEY],
      ['DELETE', 'https://reports.example.invalid/reports/' + REPORT, DELETE_KEY],
      ['PATCH', 'https://reports.example.invalid/reports/' + REPORT + '/consent', CONSENT_KEY],
      ['POST', 'https://reports.example.invalid/reports/' + REPORT + '/details', DETAILS_KEY],
      ['GET', 'https://reports.example.invalid/config/country/lk', undefined],
    ];
    expectedRequests.forEach(([method, url, key], index) => {
      const [actualUrl, options] = fetch.mock.calls[index];
      const headers = options?.headers as Headers;
      expect([options?.method ?? 'GET', actualUrl, headers.get('Idempotency-Key') ?? undefined]).toEqual([
        method, url, key,
      ]);
      if (index < 7) expect(headers.get('Authorization')).toBe('Bearer test-user-access');
      else expect(headers.has('Authorization')).toBe(false);
    });
  });

  it('accepts a create replay response and leaves retry-key ownership to the action', async () => {
    const fetch = jest.spyOn(global, 'fetch')
      .mockResolvedValueOnce(response(receipt, 201))
      .mockResolvedValueOnce(response(receipt, 200));

    await createReport(createRequest, CREATE_KEY);
    await createReport(createRequest, CREATE_KEY);

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls.map(([, options]) => (options?.headers as Headers).get('Idempotency-Key')))
      .toEqual([CREATE_KEY, CREATE_KEY]);
  });

  it('marks a create timeout uncertain and retries only when called again with the same key', async () => {
    jest.useFakeTimers();
    const fetch = jest.spyOn(global, 'fetch').mockImplementationOnce((_input, options) =>
      new Promise((_resolve, reject) => {
        options?.signal?.addEventListener('abort', () => reject(new Error('private text and token must not escape')));
      }),
    ).mockResolvedValueOnce(response(receipt, 200));

    const firstAttempt = createReport(createRequest, CREATE_KEY);
    const timeout = expect(firstAttempt).rejects.toMatchObject({
      kind: 'timeout',
      outcomeUncertain: true,
    });
    await jest.advanceTimersByTimeAsync(30_000);
    await timeout;
    await expect(createReport(createRequest, CREATE_KEY)).resolves.toMatchObject({ report_id: REPORT });

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls.map(([, options]) => (options?.headers as Headers).get('Idempotency-Key')))
      .toEqual([CREATE_KEY, CREATE_KEY]);
    await expect(firstAttempt).rejects.toMatchObject({ outcomeUncertain: true });
    try {
      await firstAttempt;
    } catch (error) {
      expect(reportErrorKey(error)).toBe('errors.uncertain');
      expect((error as Error).message).not.toContain('private text');
    }
  });

  it('maps validated 4xx and 5xx reporting envelopes to local translation keys', async () => {
    jest.spyOn(global, 'fetch')
      .mockResolvedValueOnce(response({
        error: { code: 'PREPARATION_EXPIRED', message_key: 'reporting.errors.expired', retryable: false },
      }, 410))
      .mockResolvedValueOnce(response({
        error: { code: 'PROCESSING_UNAVAILABLE', message_key: 'reporting.errors.unavailable', retryable: true },
      }, 503, { 'Retry-After': '45' }));

    const expired = getReport(REPORT);
    await expect(expired).rejects.toMatchObject({
      status: 410,
      reportError: { code: 'PREPARATION_EXPIRED', message_key: 'reporting.errors.expired' },
    });
    try {
      await expired;
    } catch (error) {
      expect(reportErrorKey(error)).toBe('errors.expired');
    }

    const unavailable = getReport(REPORT);
    await expect(unavailable).rejects.toMatchObject({
      status: 503,
      retryAfterSeconds: 45,
      reportError: { code: 'PROCESSING_UNAVAILABLE', message_key: 'reporting.errors.unavailable' },
    });
    try {
      await unavailable;
    } catch (error) {
      expect(reportErrorKey(error)).toBe('errors.unavailable');
    }
  });

  it('does not log or expose private request, response, header, or token values', async () => {
    const sensitiveText = 'private incident narrative';
    const sensitiveToken = 'test-secret-token-value';
    const privateCoordinates = '6.9000,79.8000';
    const loggers = [
      jest.spyOn(console, 'log'),
      jest.spyOn(console, 'error'),
      jest.spyOn(console, 'warn'),
      jest.spyOn(console, 'info'),
    ];
    jest.spyOn(global, 'fetch').mockRejectedValue(new Error(
      `${sensitiveText} ${sensitiveToken} ${privateCoordinates}`,
    ));

    let thrown: unknown;
    try {
      await createReport(createRequest, CREATE_KEY);
    } catch (error) {
      thrown = error;
    }
    expect(thrown).toBeInstanceOf(ApiError);
    expect(thrown).toMatchObject({ kind: 'network', outcomeUncertain: true });
    expect(reportErrorKey(thrown)).toBe('errors.uncertain');
    expect((thrown as Error).message).not.toContain(sensitiveText);
    expect((thrown as Error).message).not.toContain(sensitiveToken);
    expect((thrown as Error).message).not.toContain(privateCoordinates);
    expect(loggers.every((logger) => logger.mock.calls.length === 0)).toBe(true);
  });

  it('keeps caller cancellation distinct and validates arguments without leaking Zod inputs', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    const controller = new AbortController();
    controller.abort();
    await expect(prepareReport(prepareRequest, controller.signal)).rejects.toMatchObject({ kind: 'cancelled' });
    await expect(createReport({ ...createRequest, source_revision: 0 } as CreateReportRequest, CREATE_KEY)).rejects.toMatchObject({
      kind: 'validation',
    });
    await expect(deleteReport('bad-report-id', DELETE_KEY)).rejects.toMatchObject({ kind: 'validation' });
    expect(fetch).not.toHaveBeenCalled();
  });
});
