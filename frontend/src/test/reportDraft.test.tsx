import { act, renderHook } from '@testing-library/react-native';
import { randomUUID } from 'expo-crypto';

import { useAuth } from '../features/account/authContext';
import { ReportDraftProvider, useReportDraft, useReportingDraft } from '../features/reporting/reportDraft';
import {
  beginCreateAttempt,
  createEmptyReportingDraft,
  createDeviceUuid,
  editReportingDraft,
  getUsablePreparedResult,
  markCreateOutcomeRuledOut,
  markCreateOutcomeUncertain,
  setPreparedResult,
} from '../features/reporting/reportDraftState';
import type { PreparationResponse } from '../services/contracts/reporting';

jest.mock('../features/account/authContext', () => ({ useAuth: jest.fn() }));
jest.mock('expo-crypto', () => {
  let counter = 0;
  return {
    randomUUID: jest.fn(() => {
      counter += 1;
      return `00000000-0000-4000-8000-${counter.toString(16).padStart(12, '0')}`;
    }),
  };
});

const NOW = Date.parse('2026-11-09T12:00:00Z');

function prepared(draft = createEmptyReportingDraft(() => 'draft-id')) {
  const withContent = editReportingDraft(draft, { confirmedText: 'A confirmed report.', subject: 'me' }, () => 'operation-id');
  const response: PreparationResponse = {
    preparation_id: 'preparation-id',
    draft_id: withContent.draftId,
    source_revision: withContent.sourceRevision,
    country: 'lk',
    region: 'western',
    status: 'ready',
    created_at: '2026-11-09T12:00:00Z',
    expires_at: '2026-11-09T12:30:00Z',
    redacted_source_text: 'A redacted report.',
    english_text: 'A redacted report.',
    language: 'en',
    language_source: 'detected',
    translation_status: 'not_required',
  };
  return setPreparedResult(withContent, response, NOW);
}

describe('private report draft ownership', () => {
  const owner = (id?: string) => {
    jest.mocked(useAuth).mockReturnValue({ user: id ? { id, name: id, email: '' } : null } as ReturnType<typeof useAuth>);
  };
  it('retains the current draft but hides and discards it on account changes or logout', async () => {
    owner('owner-a');
    const hook = await renderHook(() => useReportDraft(), { wrapper: ReportDraftProvider });
    await act(() => { hook.result.current.update({ description: 'Owner A private words.' }); });
    const staleUpdate = hook.result.current.update;
    const staleReceipt = hook.result.current.setReceipt;
    await hook.rerender({});
    expect(hook.result.current.draft.description).toBe('Owner A private words.');
    owner('owner-b'); await hook.rerender({});
    expect(hook.result.current.draft.description).toBe('');
    await act(() => {
      staleUpdate({ description: 'A late update from A.' });
      staleReceipt({ reportId: 'old-report', submittedAt: '2026-11-09T12:00:00Z', originalText: 'Old words.' });
      hook.result.current.update({ description: 'Owner B private words.' });
    });
    expect(hook.result.current.receipt).toBeUndefined();
    owner(); await hook.rerender({});
    expect(hook.result.current.draft.description).toBe('');
    owner('owner-a'); await hook.rerender({});
    expect(hook.result.current.draft.description).toBe('');
  });

  it('creates a new account-bound draft and clears it after a successful submit', async () => {
    owner('owner-a');
    const hook = await renderHook(() => useReportingDraft(), { wrapper: ReportDraftProvider });
    const ownerADraftId = hook.result.current.draft.draftId;
    await act(() => {
      hook.result.current.updateDraft({ confirmedText: 'Private words.', subject: 'me' });
    });
    await act(() => { hook.result.current.setPreparedResult({
      preparation_id: 'preparation-id',
      draft_id: hook.result.current.draft.draftId,
      source_revision: hook.result.current.draft.sourceRevision,
      country: 'lk',
      region: 'western',
      status: 'ready',
      created_at: '2026-11-09T12:00:00Z',
      expires_at: '2026-11-09T12:30:00Z',
      redacted_source_text: 'Redacted words.',
      english_text: 'Redacted words.',
      language: 'en',
      language_source: 'detected',
      translation_status: 'not_required',
    }, NOW); });
    let key = '';
    await act(() => { key = hook.result.current.beginCreateAttempt(NOW); });
    await act(() => {
      hook.result.current.completeSuccessfulSubmit(key, {
        reportId: '00000000-0000-4000-8000-000000000201',
        referenceCode: 'SS-2026-0001',
        receivedAt: '2026-11-09T12:00:00Z',
        status: 'received',
        consentChoice: 'anonymous',
        consentNoticeVersion: 'v1',
        consentNoticeLocale: 'en',
        consentNotice: {
          published: true,
          text_needs_native_review: false,
          title: 'Consent title',
          intro: 'Consent introduction.',
          option_anonymous_label: 'Stay anonymous',
          option_anonymous_text: 'Your name will not be shared.',
          option_share_label: 'Share my identity',
          option_share_text: 'Your name may be shared.',
          footer: 'You can change this later.',
        },
        demo: false,
      });
    });
    expect(hook.result.current.draft.confirmedText).toBe('');
    expect(hook.result.current.draft.idempotencyKey).toBeUndefined();
    expect(hook.result.current.reportingReceipt).toEqual({
      reportId: '00000000-0000-4000-8000-000000000201',
      referenceCode: 'SS-2026-0001',
      receivedAt: '2026-11-09T12:00:00Z',
      status: 'received',
      consentChoice: 'anonymous',
      consentNoticeVersion: 'v1',
      consentNoticeLocale: 'en',
      consentNotice: {
        published: true,
        text_needs_native_review: false,
        title: 'Consent title',
        intro: 'Consent introduction.',
        option_anonymous_label: 'Stay anonymous',
        option_anonymous_text: 'Your name will not be shared.',
        option_share_label: 'Share my identity',
        option_share_text: 'Your name may be shared.',
        footer: 'You can change this later.',
      },
      demo: false,
    });
    expect(hook.result.current.draft.draftId).not.toBe(ownerADraftId);

    owner('owner-b');
    await hook.rerender({});
    expect(hook.result.current.draft.confirmedText).toBe('');
    expect(hook.result.current.reportingReceipt).toBeUndefined();
    expect(hook.result.current.draft.draftId).not.toBe(ownerADraftId);
  });

  it('discards the rich draft on account change and Start over, and ignores stale owner updates', async () => {
    owner('owner-a');
    const hook = await renderHook(() => useReportingDraft(), { wrapper: ReportDraftProvider });
    await act(() => {
      hook.result.current.updateDraft({ confirmedText: 'Owner A private words.', subject: 'someone_else' });
    });
    const staleUpdate = hook.result.current.updateDraft;

    owner('owner-b');
    await hook.rerender({});
    expect(hook.result.current.draft.confirmedText).toBe('');
    await act(() => { staleUpdate({ confirmedText: 'Late owner A update.' }); });
    expect(hook.result.current.draft.confirmedText).toBe('');

    await act(() => {
      hook.result.current.updateDraft({ confirmedText: 'Start-over words.' });
      hook.result.current.startOver();
    });
    expect(hook.result.current.draft.confirmedText).toBe('');

    owner();
    await hook.rerender({});
    expect(hook.result.current.draft.confirmedText).toBe('');
  });

  it('removes legacy raw coordinates when prepare succeeds', async () => {
    owner('owner-a');
    const hook = await renderHook(
      () => ({ reporting: useReportingDraft(), legacy: useReportDraft() }),
      { wrapper: ReportDraftProvider },
    );
    await act(() => {
      hook.result.current.legacy.update({
        description: 'A confirmed report.',
        location: { latitude: 6.912345, longitude: 79.86321, source: 'device' },
      });
    });
    const { draft } = hook.result.current.reporting;
    await act(() => { hook.result.current.reporting.setPreparedResult({
      preparation_id: 'preparation-id',
      draft_id: draft.draftId,
      source_revision: draft.sourceRevision,
      country: 'lk',
      region: 'western',
      status: 'ready',
      created_at: '2026-11-09T12:00:00Z',
      expires_at: '2026-11-09T12:30:00Z',
      redacted_source_text: 'A redacted report.',
      english_text: 'A redacted report.',
      language: 'en',
      language_source: 'detected',
      translation_status: 'not_required',
      location_kind: 'coarse_point',
      location: {
        kind: 'coarse_point',
        grid_id: 'grid-1',
        centroid_latitude: 6.9,
        centroid_longitude: 79.8,
        resolution_m: 1000,
      },
    }, NOW); });
    expect(hook.result.current.legacy.draft.location).toBeUndefined();
    expect(hook.result.current.reporting.draft.location).toEqual({ kind: 'coarse_point' });
  });
});

describe('reporting draft state rules', () => {
  it('uses the Expo Crypto UUID generator', () => {
    const uuid = createDeviceUuid();
    expect(uuid).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(randomUUID).toHaveBeenCalled();
  });

  it('defaults the subject to unset and consent to anonymous', () => {
    const draft = createEmptyReportingDraft(() => 'generated-id');
    expect(draft.subject).toBeUndefined();
    expect(draft.consentChoice).toBe('anonymous');
  });

  it.each([
    ['text', { confirmedText: 'Edited words.' }],
    ['time', { timePeriod: 'evening' as const }],
    ['location', { location: { kind: 'approximate' as const, latitude: 6.91, longitude: 79.86 } }],
  ])('invalidates preparation and advances operation and revision after a %s edit', (_label, patch) => {
    const draft = prepared();
    const changed = editReportingDraft(draft, patch, () => 'new-operation-id');
    expect(changed.preparedResult).toBeUndefined();
    expect(changed.sourceRevision).toBe(draft.sourceRevision + 1);
    expect(changed.operationId).toBe('new-operation-id');
  });

  it('reuses an uncertain create key and only replaces it after a ruled-out attempt and content edit', () => {
    let generatedKeyCount = 0;
    const createKey = () => `key-${++generatedKeyCount}`;
    const draft = prepared();
    const first = beginCreateAttempt(draft, NOW, createKey);
    const uncertain = markCreateOutcomeUncertain(first.draft, first.idempotencyKey);

    const retry = beginCreateAttempt(uncertain, NOW, createKey);
    expect(retry.idempotencyKey).toBe(first.idempotencyKey);
    expect(generatedKeyCount).toBe(1);
    expect(() => editReportingDraft(uncertain, { confirmedText: 'Changed while uncertain.' }, createKey))
      .toThrow('create_outcome_unresolved');
    const freshPreparation = {
      preparation_id: 'replacement-preparation',
      draft_id: uncertain.draftId,
      source_revision: uncertain.sourceRevision,
      country: 'lk',
      region: 'western',
      status: 'ready' as const,
      created_at: '2026-11-09T12:00:00Z',
      expires_at: '2026-11-09T12:30:00Z',
      redacted_source_text: 'A redacted report.',
      english_text: 'A redacted report.',
      language: 'en' as const,
      language_source: 'detected' as const,
      translation_status: 'not_required' as const,
    };
    const refreshedOperation = editReportingDraft(uncertain, { operationId: 'refreshed-operation-id' });
    const refreshedPreparation = setPreparedResult(refreshedOperation, freshPreparation, NOW);
    expect(refreshedPreparation.idempotencyKey).toBe(first.idempotencyKey);
    expect(refreshedPreparation.createAttemptStatus).toBe('uncertain');
    expect(refreshedPreparation.preparedResult?.preparationId).toBe('replacement-preparation');

    const ruledOut = markCreateOutcomeRuledOut(uncertain, first.idempotencyKey);
    expect(beginCreateAttempt(ruledOut, NOW, createKey).idempotencyKey).toBe(first.idempotencyKey);
    const edited = editReportingDraft(ruledOut, { confirmedText: 'A corrected report.' }, () => 'new-operation-id');
    expect(edited.idempotencyKey).toBeUndefined();
    expect(edited.preparedResult).toBeUndefined();
    const reprepared = {
      ...edited,
      preparedResult: { ...draft.preparedResult!, expiresAt: '2026-11-09T12:30:00Z' },
    };
    expect(beginCreateAttempt(reprepared, NOW, createKey).idempotencyKey).toBe('key-2');
  });

  it('requires a subject and an unexpired preparation before create', () => {
    const noSubject = setPreparedResult(createEmptyReportingDraft(() => 'draft-id'), {
      preparation_id: 'preparation-id',
      draft_id: 'draft-id',
      source_revision: 1,
      country: 'lk',
      region: 'western',
      status: 'ready',
      created_at: '2026-11-09T12:00:00Z',
      expires_at: '2026-11-09T12:30:00Z',
      redacted_source_text: 'Redacted words.',
      english_text: 'Redacted words.',
      language: 'en',
      language_source: 'detected',
      translation_status: 'not_required',
    }, NOW);
    expect(() => beginCreateAttempt(noSubject, NOW, () => 'unused')).toThrow('subject_required');

    const expired = prepared();
    expect(getUsablePreparedResult(expired, Date.parse('2026-11-09T12:30:00Z'))).toBeUndefined();
    expect(() => beginCreateAttempt(expired, Date.parse('2026-11-09T12:30:00Z'), () => 'unused'))
      .toThrow('prepared_result_expired');
  });

  it('drops raw coordinates after prepare and retains only coarse location or district identity', () => {
    const coordinateDraft = editReportingDraft(prepared(), {
      location: { kind: 'approximate', latitude: 6.912345, longitude: 79.86321 },
    }, () => 'location-operation');
    const coarseResponse: PreparationResponse = {
      preparation_id: 'preparation-id',
      draft_id: coordinateDraft.draftId,
      source_revision: coordinateDraft.sourceRevision,
      country: 'lk',
      region: 'western',
      status: 'ready',
      created_at: '2026-11-09T12:00:00Z',
      expires_at: '2026-11-09T12:30:00Z',
      redacted_source_text: 'A redacted report.',
      english_text: 'A redacted report.',
      language: 'en',
      language_source: 'detected',
      translation_status: 'not_required',
      location_kind: 'coarse_point',
      location: {
        kind: 'coarse_point',
        grid_id: 'grid-1',
        centroid_latitude: 6.9,
        centroid_longitude: 79.8,
        resolution_m: 1000,
      },
    };
    const coarseDraft = setPreparedResult(coordinateDraft, coarseResponse, NOW);
    expect(coarseDraft.location).toEqual({ kind: 'coarse_point' });
    expect(JSON.stringify(coarseDraft)).not.toContain('6.912345');
    expect(JSON.stringify(coarseDraft)).not.toContain('79.86321');

    const districtDraft = editReportingDraft(prepared(), {
      location: { kind: 'district', districtId: 'district-1' },
    }, () => 'district-operation');
    const districtResponse = {
      ...coarseResponse,
      draft_id: districtDraft.draftId,
      source_revision: districtDraft.sourceRevision,
      location_kind: 'district' as const,
      location: { kind: 'district' as const, district_id: 'district-1' },
    };
    expect(setPreparedResult(districtDraft, districtResponse, NOW).location)
      .toEqual({ kind: 'district', districtId: 'district-1' });
  });
});
