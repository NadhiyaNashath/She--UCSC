import { selectServices } from '../services';
import { env } from '../config/env';
import { getSupabaseClient } from '../services/auth/supabaseClient';
import { reportSubmissionSchema } from '../services/contracts/incident';

jest.mock('../services/auth/supabaseClient', () => ({
  getSupabaseClient: jest.fn(),
}));

describe('report services', () => {
  const originalEnvironment = { ...env };
  const ownerId = '11111111-1111-4111-8111-111111111111';
  const session = {
    user: { id: ownerId },
    access_token: 'test-user-access',
    refresh_token: 'test-user-refresh',
    expires_at: Math.floor(Date.now() / 1000) + 3600,
  };
  const request = {
    draft_id: '00000000-0000-4000-8000-000000000001',
    operation_id: '00000000-0000-4000-8000-000000000002',
    country: 'lk',
    region: 'lk',
    source_revision: 1,
    input_method: 'text' as const,
    confirmed_text: 'Private fictional test text.',
  };
  const createRequest = {
    country: 'lk',
    region: 'lk',
    preparation_id: '00000000-0000-4000-8000-000000000003',
    source_revision: 1,
    subject: 'someone_else' as const,
    consent_notice_version: 'v1',
    notice_locale: 'en' as const,
  };

  beforeEach(() => {
    env.apiBaseUrl = 'https://reports.example.invalid';
    env.apiPrefix = '';
    jest.mocked(getSupabaseClient).mockReturnValue({
      auth: { getSession: async () => ({ data: { session }, error: null }) },
    } as unknown as ReturnType<typeof getSupabaseClient>);
  });

  afterEach(() => {
    Object.assign(env, originalEnvironment);
    jest.restoreAllMocks();
  });

  it('accepts a report with only a description; context stays optional', () => {
    expect(reportSubmissionSchema.safeParse({ description: 'Someone followed me home.', inputMethod: 'typed' }).success).toBe(true);
    expect(reportSubmissionSchema.safeParse({ description: 'short', inputMethod: 'typed' }).success).toBe(false);
  });

  it('returns labelled synthetic demo results in mock mode without sending or storing report text', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    const { reports } = selectServices('mock');
    const prepared = await reports.prepareReport(request);
    expect(prepared.mode).toBe('demo');
    if (prepared.mode !== 'demo') throw new Error('Expected demo result.');
    expect(prepared.label).toContain('DEMO ONLY');
    expect(prepared.data.redacted_source_text).toContain('DEMO ONLY');
    expect(prepared.data.redacted_source_text).not.toContain(request.confirmed_text);

    const legacy = await reports.submitReport({ description: request.confirmed_text, inputMethod: 'typed' });
    expect(legacy.reportId).toMatch(/^demo-report-/);
    expect(legacy.originalText).toContain('DEMO ONLY');
    expect(legacy.originalText).not.toContain(request.confirmed_text);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('labels every mock reporting operation as demo and never calls the API', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    const { reports } = selectServices('mock');
    const results = await Promise.all([
      reports.createReport(createRequest, '00000000-0000-4000-8000-000000000010'),
      reports.getReport('00000000-0000-4000-8000-000000000101'),
      reports.withdrawReport('00000000-0000-4000-8000-000000000101', '00000000-0000-4000-8000-000000000011'),
      reports.deleteReport('00000000-0000-4000-8000-000000000101', '00000000-0000-4000-8000-000000000012'),
      reports.updateConsent('00000000-0000-4000-8000-000000000101', {
        share_identity: false,
        notice_version: 'v1',
        notice_locale: 'en',
      }, '00000000-0000-4000-8000-000000000013'),
      reports.addTapDetails('00000000-0000-4000-8000-000000000101', { lighting: 'unknown' },
        '00000000-0000-4000-8000-000000000014'),
      reports.getConsentNotice('lk', 'v1', 'en'),
    ]);

    expect(results.every((result) => result.mode === 'demo' && result.label.includes('DEMO ONLY'))).toBe(true);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('calls the real prepare route in API mode and labels the result as API-backed', async () => {
    const response = {
      preparation_id: '00000000-0000-4000-8000-000000000003',
      draft_id: request.draft_id,
      source_revision: 1,
      country: 'lk',
      region: 'lk',
      status: 'ready',
      created_at: '2026-11-25T10:00:00Z',
      expires_at: '2026-11-25T10:30:00Z',
      redacted_source_text: '[REDACTED] Fictional incident description.',
      english_text: '[REDACTED] Fictional incident description.',
      language: 'en',
      language_source: 'detected',
      translation_status: 'not_required',
    };
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers(),
      text: async () => JSON.stringify(response),
    } as Response);
    const api = selectServices('api');
    const result = await api.reports.prepareReport(request, { userId: ownerId });

    expect(result).toMatchObject({ mode: 'api', data: { preparation_id: response.preparation_id } });
    expect(fetch.mock.calls[0][0]).toBe('https://reports.example.invalid/reports/prepare');
    expect((fetch.mock.calls[0][1]?.headers as Headers).get('Authorization')).toBe('Bearer test-user-access');
    expect(JSON.parse(fetch.mock.calls[0][1]?.body as string)).toMatchObject({
      draft_id: request.draft_id,
      operation_id: request.operation_id,
      source_revision: request.source_revision,
    });
  });

  it('does not route the deprecated legacy submit method to the live API', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    const api = selectServices('api');
    await expect(api.reports.submitReport({ description: 'Someone followed me home.', inputMethod: 'typed' }))
      .rejects.toMatchObject({ kind: 'not-implemented' });
    expect(fetch).not.toHaveBeenCalled();
  });
});
